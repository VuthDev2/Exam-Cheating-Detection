"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useQueryClient } from "@tanstack/react-query";
import { monitoringApi } from "@/lib/api";
import { getAccessToken } from "@/lib/api/client";
import { getApiErrorMessage } from "@/lib/api/errors";
import { eventTypeLabel } from "@/features/monitoring/constants";
import {
  studentExamSessionsQueryKeys,
  useExamSession,
  useStudentExamContext,
} from "@/features/exam-sessions/queries";
import type { StudentMonitoringSession } from "@/types";
import type { StudentCameraStatus } from "@/features/student/student-ui";
import {
  getIceServers,
  isCandidateInit,
  MAX_WEBRTC_VIEWERS,
  supportsWebRtc,
} from "@/lib/webrtc";

export interface RecentDetectionItem {
  id: string;
  time: string;
  events: string[];
  snapshot?: string;
}

export interface StudentExamMonitoringValue {
  sessionId: string;
  monitoring: StudentMonitoringSession | null;
  setStoredMonitoring: React.Dispatch<
    React.SetStateAction<StudentMonitoringSession | null>
  >;
  stream: MediaStream | null;
  capturing: boolean;
  cameraStatus: StudentCameraStatus;
  cameraError: string | null;
  screenStatus: "idle" | "recording" | "denied" | "unavailable" | "error";
  screenSurfaceError: string | null;
  audioStatus: "idle" | "listening" | "denied" | "unavailable";
  networkStatus: "idle" | "uploading" | "reconnecting" | "recovered" | "unavailable";
  lastObservations: Record<string, unknown> | null;
  recentDetections: RecentDetectionItem[];
  calibrationProgress: {
    samples: number;
    required: number;
    calibrated: boolean;
  } | null;
  voiceAlerts: boolean;
  setVoiceAlerts: React.Dispatch<React.SetStateAction<boolean>>;
  startCamera: () => Promise<void>;
  stopCamera: (expected?: boolean) => void;
  startScreenRecording: () => Promise<void>;
  stopScreenRecording: () => void;
  sessionEnded: boolean;
}

const StudentExamMonitoringContext =
  createContext<StudentExamMonitoringValue | null>(null);

export function useOptionalStudentExamMonitoring() {
  return useContext(StudentExamMonitoringContext);
}

function cameraErrorMessage(error: unknown) {
  const err = error as { name?: string; message?: string } | null;
  const name = err?.name || "";
  if (name === "NotAllowedError" || name === "PermissionDeniedError") {
    return "Camera permission was denied. Allow camera access and try again.";
  }
  if (name === "NotFoundError" || name === "DevicesNotFoundError") {
    return "No camera was found on this device.";
  }
  if (name === "NotReadableError" || name === "TrackStartError") {
    return "Your camera is being used by another app.";
  }
  return err?.message || "Camera could not be started.";
}

function speakWarning(
  events: string[],
  lastSpokenRef: { current: number }
) {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
  const now = Date.now();
  if (now - lastSpokenRef.current < 8000) return;
  lastSpokenRef.current = now;
  const labels = events.map((event) => eventTypeLabel(event));
  const text = `Attention. ${labels.join(", ")}.`;
  try {
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.rate = 1.0;
    utterance.volume = 0.85;
    window.speechSynthesis.speak(utterance);
  } catch {
    // Ignore speech synthesis errors.
  }
}

/**
 * Persistent proctoring provider mounted at /student/exams/[id]/layout.tsx
 * so camera, screen recording, microphone, and frame analysis keep running
 * seamlessly when the student navigates between check-in and /attempt.
 */
export function StudentExamMonitoringProvider({
  sessionId,
  children,
}: {
  sessionId: string;
  children: ReactNode;
}) {
  const queryClient = useQueryClient();
  const sessionQuery = useExamSession(sessionId);
  const contextQuery = useStudentExamContext(sessionId);
  const context = contextQuery.data;

  const [storedMonitoring, setStoredMonitoring] =
    useState<StudentMonitoringSession | null>(null);
  const [stream, setStream] = useState<MediaStream | null>(null);
  const [capturing, setCapturing] = useState(false);
  const [cameraStatus, setCameraStatus] = useState<StudentCameraStatus>("idle");
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [screenStatus, setScreenStatus] = useState<
    "idle" | "recording" | "denied" | "unavailable" | "error"
  >("idle");
  const [screenSurfaceError, setScreenSurfaceError] = useState<string | null>(
    null
  );
  const [audioStatus, setAudioStatus] = useState<
    "idle" | "listening" | "denied" | "unavailable"
  >("idle");
  const [networkStatus, setNetworkStatus] = useState<
    "idle" | "uploading" | "reconnecting" | "recovered" | "unavailable"
  >("idle");
  const [lastObservations, setLastObservations] = useState<Record<
    string,
    unknown
  > | null>(null);
  const [recentDetections, setRecentDetections] = useState<
    RecentDetectionItem[]
  >([]);
  const [voiceAlerts, setVoiceAlerts] = useState(true);
  const [sessionEnded, setSessionEnded] = useState(false);

  const voiceAlertsRef = useRef(true);
  const lastSpokenAtRef = useRef(0);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const screenStreamRef = useRef<MediaStream | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const recordingQueueRef = useRef<Blob[]>([]);
  const recordingUploadingRef = useRef(false);
  const audioStreamRef = useRef<MediaStream | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const audioIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const intervalRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const retryTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const inFlightRef = useRef(false);
  const expectedStopRef = useRef(false);
  const cameraStartingRef = useRef(false);
  const captureActiveRef = useRef(false);
  const unmountedRef = useRef(false);
  const retryCountRef = useRef(0);
  const trackEndedHandlerRef = useRef<(() => void) | null>(null);
  const monitoringIdRef = useRef<string | null>(null);

  useEffect(() => {
    voiceAlertsRef.current = voiceAlerts;
  }, [voiceAlerts]);

  const monitoringFromContext: StudentMonitoringSession | null =
    context?.monitoring.id
      ? {
          id: context.monitoring.id,
          status: (context.monitoring.status ??
            "pending") as StudentMonitoringSession["status"],
          calibration_status: (context.monitoring.calibration_status ??
            "not_started") as StudentMonitoringSession["calibration_status"],
          started_at: context.monitoring.started_at,
          ended_at: context.monitoring.ended_at,
        }
      : null;

  const monitoring =
    monitoringFromContext &&
    (!storedMonitoring || monitoringFromContext.id === storedMonitoring.id)
      ? monitoringFromContext
      : storedMonitoring ?? monitoringFromContext;

  useEffect(() => {
    monitoringIdRef.current = monitoring?.id ?? null;
  }, [monitoring?.id]);

  const flushRecordingQueue = async () => {
    if (recordingUploadingRef.current) return;
    recordingUploadingRef.current = true;
    const MAX_QUEUE_CHUNKS = 24;
    const RETRY_DELAYS_MS = [500, 1500, 3000];
    try {
      while (recordingQueueRef.current.length > 0) {
        if (recordingQueueRef.current.length > MAX_QUEUE_CHUNKS) {
          // Keep the first chunk (WebM header) if possible and drop oldest overflow.
          recordingQueueRef.current.splice(
            1,
            recordingQueueRef.current.length - MAX_QUEUE_CHUNKS
          );
        }
        const id = monitoringIdRef.current;
        if (!id) {
          recordingQueueRef.current = [];
          break;
        }
        const chunk = recordingQueueRef.current[0];
        let uploaded = false;
        for (let attempt = 0; attempt <= RETRY_DELAYS_MS.length; attempt += 1) {
          try {
            await monitoringApi.uploadScreenRecordingChunk(id, chunk);
            uploaded = true;
            if (attempt > 0) {
              setNetworkStatus("recovered");
            }
            break;
          } catch (error) {
            const status = (error as { status?: number } | null)?.status;
            // Do not retry deterministic 4xx client errors.
            if (typeof status === "number" && status >= 400 && status < 500) {
              break;
            }
            if (attempt < RETRY_DELAYS_MS.length) {
              setNetworkStatus("reconnecting");
              await new Promise((resolve) =>
                setTimeout(resolve, RETRY_DELAYS_MS[attempt])
              );
            }
          }
        }
        if (!uploaded) {
          // Bounded failure: drop this chunk after retries so later chunks can proceed.
        }
        recordingQueueRef.current.shift();
      }
    } finally {
      recordingUploadingRef.current = false;
    }
  };

  const stopScreenRecording = useCallback(() => {
    const scStream = screenStreamRef.current;
    screenStreamRef.current = null;
    const recorder = recorderRef.current;
    recorderRef.current = null;
    if (recorder && recorder.state !== "inactive") {
      try {
        recorder.stop();
      } catch {
        // Ignore.
      }
    }
    if (scStream) {
      scStream.getTracks().forEach((track) => track.stop());
    }
    setScreenStatus("idle");
  }, []);

  const startScreenRecording = useCallback(async () => {
    if (screenStreamRef.current || !monitoringIdRef.current) return;
    if (
      typeof navigator.mediaDevices?.getDisplayMedia !== "function" ||
      typeof MediaRecorder === "undefined"
    ) {
      setScreenStatus("unavailable");
      return;
    }
    try {
      setScreenSurfaceError(null);
      const scStream = await navigator.mediaDevices.getDisplayMedia({
        video: { displaySurface: "monitor" } as MediaTrackConstraints,
        audio: false,
      });
      if (unmountedRef.current || !captureActiveRef.current) {
        scStream.getTracks().forEach((track) => track.stop());
        return;
      }
      const [primaryTrack] = scStream.getVideoTracks();
      const displaySurface = (
        primaryTrack?.getSettings?.() as { displaySurface?: string } | undefined
      )?.displaySurface;
      if (displaySurface && displaySurface !== "monitor") {
        scStream.getTracks().forEach((track) => track.stop());
        setScreenStatus("error");
        setScreenSurfaceError(
          "Please share your entire screen, not a single tab or window."
        );
        return;
      }
      screenStreamRef.current = scStream;
      const recorder = MediaRecorder.isTypeSupported("video/webm;codecs=vp8")
        ? new MediaRecorder(scStream, { mimeType: "video/webm;codecs=vp8" })
        : new MediaRecorder(scStream);
      recorderRef.current = recorder;
      recorder.ondataavailable = (event) => {
        if (event.data && event.data.size > 0) {
          recordingQueueRef.current.push(event.data);
          void flushRecordingQueue();
        }
      };
      scStream.getVideoTracks().forEach((track) => {
        track.addEventListener("ended", () => {
          if (screenStreamRef.current === scStream) {
            stopScreenRecording();
          }
        });
      });
      recorder.start(5000);
      setScreenStatus("recording");
    } catch (error) {
      const name = (error as { name?: string } | null)?.name;
      setScreenStatus(
        name === "NotAllowedError" || name === "AbortError" ? "denied" : "error"
      );
    }
  }, [stopScreenRecording]);

  const stopAudioDetection = useCallback(() => {
    if (audioIntervalRef.current) {
      clearInterval(audioIntervalRef.current);
      audioIntervalRef.current = null;
    }
    const auStream = audioStreamRef.current;
    audioStreamRef.current = null;
    if (auStream) {
      auStream.getTracks().forEach((track) => track.stop());
    }
    const ctx = audioContextRef.current;
    audioContextRef.current = null;
    if (ctx) {
      void ctx.close().catch(() => {});
    }
    setAudioStatus("idle");
  }, []);

  const startAudioDetection = useCallback(async () => {
    if (audioStreamRef.current) return;
    if (
      !navigator.mediaDevices?.getUserMedia ||
      typeof AudioContext === "undefined"
    ) {
      setAudioStatus("unavailable");
      return;
    }
    try {
      const auStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (unmountedRef.current || !captureActiveRef.current) {
        auStream.getTracks().forEach((track) => track.stop());
        return;
      }
      audioStreamRef.current = auStream;
      const ctx = new AudioContext();
      audioContextRef.current = ctx;
      const source = ctx.createMediaStreamSource(auStream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 1024;
      source.connect(analyser);
      const samples = new Uint8Array(new ArrayBuffer(analyser.fftSize));
      audioIntervalRef.current = setInterval(() => {
        const id = monitoringIdRef.current;
        if (!id) return;
        analyser.getByteTimeDomainData(samples);
        let sum = 0;
        for (let i = 0; i < samples.length; i += 1) {
          const v = (samples[i] - 128) / 128;
          sum += v * v;
        }
        const level = Math.min(1, Math.round(Math.sqrt(sum / samples.length) * 100) / 100);
        if (level > 0.02) {
          void monitoringApi
            .submitAudio(id, level)
            .then((result) => {
              if (result.recorded_events.length > 0 && voiceAlertsRef.current) {
                speakWarning(result.recorded_events, lastSpokenAtRef);
              }
            })
            .catch(() => {});
        }
      }, 1000);
      setAudioStatus("listening");
    } catch {
      setAudioStatus("denied");
    }
  }, []);

  const stopCaptureLoop = useCallback(() => {
    captureActiveRef.current = false;
    if (intervalRef.current) {
      clearTimeout(intervalRef.current);
      intervalRef.current = null;
    }
    if (retryTimerRef.current) {
      clearTimeout(retryTimerRef.current);
      retryTimerRef.current = null;
    }
    inFlightRef.current = false;
  }, []);

  const stopCamera = useCallback(
    (expected = true) => {
      expectedStopRef.current = expected;
      stopCaptureLoop();
      stopScreenRecording();
      stopAudioDetection();
      if (streamRef.current) {
        streamRef.current.getTracks().forEach((track) => {
          if (trackEndedHandlerRef.current) {
            track.removeEventListener("ended", trackEndedHandlerRef.current);
          }
          track.stop();
        });
        streamRef.current = null;
      }
      trackEndedHandlerRef.current = null;
      if (videoRef.current) videoRef.current.srcObject = null;
      setStream(null);
      setCapturing(false);
      if (expected) {
        setCameraStatus((prev) => (prev === "disconnected" ? prev : "idle"));
      }
    },
    [stopAudioDetection, stopCaptureLoop, stopScreenRecording]
  );

  const captureFrameRef = useRef<() => Promise<void>>(async () => {});

  const scheduleNextCapture = (delayMs: number) => {
    if (!streamRef.current || unmountedRef.current || !captureActiveRef.current) {
      return;
    }
    if (intervalRef.current) clearTimeout(intervalRef.current);
    intervalRef.current = setTimeout(() => {
      if (unmountedRef.current || !captureActiveRef.current) return;
      void captureFrameRef.current();
    }, delayMs);
  };

  const captureFrame = async () => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    const activeId = monitoringIdRef.current;
    if (unmountedRef.current || !captureActiveRef.current) return;
    if (!video || !canvas || !activeId || !streamRef.current) return;
    if (inFlightRef.current) {
      scheduleNextCapture(1000);
      return;
    }
    if (video.readyState < 2) {
      scheduleNextCapture(400);
      return;
    }
    inFlightRef.current = true;
    let nextDelay = 1000;
    const frameStart = performance.now();
    setNetworkStatus("uploading");
    try {
      const width = video.videoWidth || 640;
      const height = video.videoHeight || 480;
      canvas.width = width;
      canvas.height = height;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.drawImage(video, 0, 0, width, height);
      const blob = await new Promise<Blob | null>((resolve) =>
        canvas.toBlob(resolve, "image/jpeg", 0.7)
      );
      if (!blob || unmountedRef.current) return;
      const result = await monitoringApi.submitFrame(activeId, blob);
      if (unmountedRef.current) return;
      retryCountRef.current = 0;
      setNetworkStatus((prev) => {
        if (prev === "reconnecting" || prev === "unavailable") {
          window.setTimeout(() => setNetworkStatus("idle"), 1500);
          return "recovered";
        }
        return "idle";
      });
      setLastObservations(result);
      const events = Array.isArray(result.recorded_events)
        ? (result.recorded_events as string[])
        : [];
      if (events.length > 0) {
        const snapshot = canvas.toDataURL("image/jpeg", 0.5);
        const nowLabel = new Date().toLocaleTimeString([], {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
        });
        setRecentDetections((prev) => [
          {
            id: `${Date.now()}-${Math.random()}`,
            time: nowLabel,
            events,
            snapshot,
          },
          ...prev.slice(0, 4),
        ]);
        if (voiceAlertsRef.current) {
          speakWarning(events, lastSpokenAtRef);
        }
      }
      const cal = result.calibration as
        | { calibrated?: boolean; samples?: number; required?: number }
        | undefined;
      if (cal && typeof cal === "object") {
        const isCalibrated = cal.calibrated === true;
        nextDelay = isCalibrated ? 1000 : 400;
        setStoredMonitoring((prev) =>
          prev
            ? {
                ...prev,
                calibration_status: isCalibrated ? "calibrated" : "collecting",
                status: isCalibrated ? "monitoring" : "calibrating",
              }
            : prev
        );
        if (isCalibrated) {
          void queryClient.invalidateQueries({
            queryKey: studentExamSessionsQueryKeys.context(sessionId),
          });
        }
      }
    } catch (error) {
      const apiError = error as { status?: number };
      const status = apiError?.status ?? 0;
      const message = getApiErrorMessage(error);
      if (status === 404 || status === 409 || status === 410 || status === 403) {
        setSessionEnded(true);
        setCameraError(message);
        setCameraStatus("error");
        stopCamera(true);
        return;
      }
      if (status === 0 || status === 429 || (status >= 500 && status < 600)) {
        retryCountRef.current += 1;
        if (retryCountRef.current > 5) {
          retryCountRef.current = 0;
          setNetworkStatus("unavailable");
          setCameraError("Network temporarily unavailable.");
          scheduleNextCapture(5000);
          return;
        }
        setNetworkStatus("reconnecting");
        scheduleNextCapture(Math.min(1000 * Math.pow(2, retryCountRef.current - 1), 30000));
        return;
      }
      setCameraError(message);
      setNetworkStatus("unavailable");
      scheduleNextCapture(2000);
    } finally {
      inFlightRef.current = false;
      if (!unmountedRef.current && captureActiveRef.current && !sessionEnded) {
        const elapsed = performance.now() - frameStart;
        scheduleNextCapture(Math.max(50, nextDelay - elapsed));
      }
    }
  };

  useEffect(() => {
    captureFrameRef.current = captureFrame;
  });

  const handleTrackEnded = useCallback(() => {
    if (expectedStopRef.current || unmountedRef.current) return;
    stopCamera(false);
    setCameraStatus("disconnected");
    setCameraError("Camera disconnected.");
  }, [stopCamera]);

  const startCamera = async () => {
    if (unmountedRef.current || streamRef.current || cameraStartingRef.current) {
      return;
    }
    cameraStartingRef.current = true;
    expectedStopRef.current = false;
    setCameraError(null);
    setCameraStatus("starting");
    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraError("Camera access is not supported in this browser.");
      setCameraStatus("error");
      cameraStartingRef.current = false;
      return;
    }
    try {
      const camStream = await navigator.mediaDevices.getUserMedia({
        video: { width: 640, height: 480 },
      });
      if (unmountedRef.current) {
        camStream.getTracks().forEach((track) => track.stop());
        cameraStartingRef.current = false;
        return;
      }
      streamRef.current = camStream;
      setStream(camStream);
      trackEndedHandlerRef.current = handleTrackEnded;
      camStream.getVideoTracks().forEach((track) => {
        track.addEventListener("ended", handleTrackEnded);
      });
      if (videoRef.current) videoRef.current.srcObject = camStream;
      setCapturing(true);
      setCameraStatus("ready");
      captureActiveRef.current = true;
      retryCountRef.current = 0;
      setNetworkStatus("idle");
      scheduleNextCapture(400);
      void startAudioDetection();
    } catch (error) {
      setCameraError(cameraErrorMessage(error));
      setCameraStatus("error");
    } finally {
      cameraStartingRef.current = false;
    }
  };

  useEffect(() => {
    unmountedRef.current = false;
    return () => {
      unmountedRef.current = true;
      stopCamera(true);
    };
  }, [stopCamera]);

  useEffect(() => {
    const active =
      monitoring?.status === "connecting" ||
      monitoring?.status === "calibrating" ||
      monitoring?.status === "monitoring";
    const isTerminal =
      sessionQuery.data?.status === "finished" ||
      sessionQuery.data?.status === "cancelled";
    if (active && !streamRef.current && !isTerminal) {
      void startCamera();
    }
    if (!active && streamRef.current) {
      stopCamera(true);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [monitoring?.status, sessionQuery.data?.status]);

  useEffect(() => {
    if (!capturing || !monitoring?.id) return;
    const token = getAccessToken();
    if (!token || typeof window === "undefined") return;

    const apiBase =
      process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, "") || "/api/v1";
    const wsBase = apiBase.startsWith("http")
      ? `${apiBase.replace(/^http/, "ws")}/ws`
      : `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.hostname}:8000/api/v1/ws`;
    const channel = `monitoring:${monitoring.id}`;

    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(`${wsBase}?token=${encodeURIComponent(token)}`);
    } catch {
      return;
    }

    const liveCanvas = document.createElement("canvas");
    liveCanvas.width = 320;
    liveCanvas.height = 240;
    const liveCtx = liveCanvas.getContext("2d");

    // Direct WebRTC streams for viewers (supervisors and administrators).
    // Each viewer is a separate peer connection. Viewers are removed when
    // their connection fails or when the stream stops.
    const peers = new Map<string, RTCPeerConnection>();
    const pendingIce = new Map<string, RTCIceCandidateInit[]>();

    const sendRtc = (payload: Record<string, unknown>) => {
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(
          JSON.stringify({ action: "webrtc_signal", channel, ...payload })
        );
      }
    };

    const closePeer = (peerId: string) => {
      const pc = peers.get(peerId);
      if (!pc) return;
      peers.delete(peerId);
      pendingIce.delete(peerId);
      pc.onicecandidate = null;
      pc.onconnectionstatechange = null;
      try {
        pc.close();
      } catch {
        // Ignore close errors.
      }
    };

    const closeAllPeers = () => {
      for (const peerId of Array.from(peers.keys())) closePeer(peerId);
    };

    const startPeer = async (peerId: string) => {
      const stream = streamRef.current;
      if (!supportsWebRtc() || !stream) return;
      if (!peers.has(peerId) && peers.size >= MAX_WEBRTC_VIEWERS) {
        for (const [id, pc] of Array.from(peers.entries())) {
          if (
            pc.connectionState === "failed" ||
            pc.connectionState === "closed" ||
            pc.connectionState === "disconnected"
          ) {
            closePeer(id);
          }
        }
        if (peers.size >= MAX_WEBRTC_VIEWERS) return;
      }
      closePeer(peerId);
      let pc: RTCPeerConnection;
      try {
        pc = new RTCPeerConnection({ iceServers: getIceServers() });
      } catch {
        return;
      }
      peers.set(peerId, pc);
      pc.onicecandidate = (event) => {
        if (event.candidate) {
          sendRtc({
            peer_id: peerId,
            kind: "ice",
            candidate: event.candidate.toJSON(),
          });
        }
      };
      pc.onconnectionstatechange = () => {
        if (
          pc.connectionState === "failed" ||
          pc.connectionState === "closed"
        ) {
          closePeer(peerId);
        }
      };
      stream.getTracks().forEach((track) => {
        pc.addTrack(track, stream);
      });
      try {
        const offer = await pc.createOffer();
        await pc.setLocalDescription(offer);
        sendRtc({
          peer_id: peerId,
          kind: "offer",
          sdp: pc.localDescription?.sdp ?? offer.sdp ?? "",
        });
      } catch {
        closePeer(peerId);
      }
    };

    const handleSignal = async (raw: Record<string, unknown>) => {
      const peerId = raw.peer_id;
      if (typeof peerId !== "string") return;
      const pc = peers.get(peerId);
      if (!pc) return;
      try {
        if (raw.kind === "answer" && typeof raw.sdp === "string") {
          await pc.setRemoteDescription({ type: "answer", sdp: raw.sdp });
          const queued = pendingIce.get(peerId);
          if (queued) {
            pendingIce.delete(peerId);
            for (const candidate of queued) {
              await pc.addIceCandidate(candidate).catch(() => {});
            }
          }
        } else if (raw.kind === "ice" && isCandidateInit(raw.candidate)) {
          if (pc.remoteDescription) {
            await pc.addIceCandidate(raw.candidate);
          } else {
            const queued = pendingIce.get(peerId) ?? [];
            queued.push(raw.candidate);
            pendingIce.set(peerId, queued);
          }
        }
      } catch {
        // Ignore malformed or out-of-order signaling messages.
      }
    };

    if (ws) {
      ws.onopen = () => {
        if (ws?.readyState === WebSocket.OPEN) {
          // Subscribe so this browser receives viewer stream requests.
          ws.send(JSON.stringify({ action: "subscribe", channel }));
        }
      };
      ws.onmessage = (event) => {
        let parsed: unknown;
        try {
          parsed = JSON.parse(String(event.data));
        } catch {
          return;
        }
        if (!parsed || typeof parsed !== "object") return;
        const data = parsed as Record<string, unknown>;
        if (data.type === "webrtc_request" && typeof data.peer_id === "string") {
          void startPeer(data.peer_id);
        } else if (
          data.type === "webrtc_signal" &&
          typeof data.peer_id === "string"
        ) {
          void handleSignal(data);
        }
      };
      ws.onclose = () => {
        closeAllPeers();
      };
    }

    const timer = setInterval(() => {
      const video = videoRef.current;
      if (
        !ws ||
        ws.readyState !== WebSocket.OPEN ||
        ws.bufferedAmount > 128_000 ||
        !video ||
        video.readyState < 2 ||
        !liveCtx
      ) {
        return;
      }
      liveCtx.drawImage(video, 0, 0, 320, 240);
      const dataUrl = liveCanvas.toDataURL("image/jpeg", 0.45);
      ws.send(
        JSON.stringify({
          action: "live_frame",
          channel,
          frame: dataUrl,
        })
      );
    }, 125);

    return () => {
      clearInterval(timer);
      closeAllPeers();
      ws?.close();
    };
  }, [capturing, monitoring?.id]);

  const rawCalibration = lastObservations?.calibration as
    | { samples?: unknown; required?: unknown; calibrated?: unknown }
    | undefined;
  const calibrationProgress =
    rawCalibration && typeof rawCalibration === "object"
      ? {
          samples: Number(rawCalibration.samples ?? 0),
          required: Number(rawCalibration.required ?? 0),
          calibrated: rawCalibration.calibrated === true,
        }
      : null;

  return (
    <StudentExamMonitoringContext.Provider
      value={{
        sessionId,
        monitoring,
        setStoredMonitoring,
        stream,
        capturing,
        cameraStatus,
        cameraError,
        screenStatus,
        screenSurfaceError,
        audioStatus,
        networkStatus,
        lastObservations,
        recentDetections,
        calibrationProgress,
        voiceAlerts,
        setVoiceAlerts,
        startCamera,
        stopCamera,
        startScreenRecording,
        stopScreenRecording,
        sessionEnded,
      }}
    >
      {/* Hidden persistent capture elements so camera loop never stops on route change */}
      <video ref={videoRef} autoPlay playsInline muted className="hidden" />
      <canvas ref={canvasRef} className="hidden" />
      {children}
    </StudentExamMonitoringContext.Provider>
  );
}
