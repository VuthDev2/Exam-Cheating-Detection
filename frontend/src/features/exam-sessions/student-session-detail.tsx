"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  ArrowLeft,
  ArrowRight,
  CameraOff,
  CheckCircle2,
  Play,
  Square,
  Volume2,
  VolumeX,
} from "lucide-react";
import { StatusBadge } from "@/components/ui/status-badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { DetailItem, DetailList } from "@/components/ui/detail-list";
import { PageHeader } from "@/components/ui/page-header";
import { AlertMessage } from "@/components/feedback/alert-message";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { examSessionsApi, monitoringApi } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime } from "@/lib/format";
import {
  participantStatusLabel,
  participantStatusTone,
} from "@/features/participants/constants";
import { examSessionStatusLabel } from "@/features/exam-sessions/constants";
import {
  studentExamSessionsQueryKeys,
  useExamSession,
  useStudentExamContext,
} from "@/features/exam-sessions/queries";
import { studentMonitoringQueryKeys } from "@/features/monitoring/queries";
import {
  GAZE_DEVIATION_THRESHOLD,
  HEAD_TURN_THRESHOLD_DEGREES,
  eventTypeLabel,
} from "@/features/monitoring/constants";
import {
  SessionStatusBadge,
  StudentMonitoringStatusPanel,
  WorkflowProgress,
  formatScheduleRange,
  studentSurfaceClass,
  type StudentCameraStatus,
} from "@/features/student/student-ui";
import { SessionChatPanel } from "@/features/monitoring/session-chat-panel";
import { useOptionalStudentExamMonitoring } from "./student-monitoring-context";
import type { Participant, StudentMonitoringSession } from "@/types";

function drawDetectionOverlay(
  canvas: HTMLCanvasElement | null,
  observations: Record<string, unknown> | null,
  frameWidth: number,
  frameHeight: number,
  showDiagnostics = false
) {
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  if (canvas.width !== frameWidth) canvas.width = frameWidth;
  if (canvas.height !== frameHeight) canvas.height = frameHeight;
  const width = canvas.width;
  const height = canvas.height;
  ctx.clearRect(0, 0, width, height);
  if (!observations) return;

  const fontSize = Math.max(12, Math.round(width / 34));
  ctx.font = `600 ${fontSize}px ui-sans-serif, system-ui, sans-serif`;
  ctx.lineWidth = Math.max(2, Math.round(width / 220));
  ctx.textBaseline = "alphabetic";

  const faceCount = observations.face_count;
  const multipleFaces = typeof faceCount === "number" && faceCount > 1;
  const faces = Array.isArray(observations.faces)
    ? (observations.faces as Array<Record<string, unknown>>)
    : [];

  faces.forEach((face, index) => {
    const x = Number(face.x ?? 0) * width;
    const y = Number(face.y ?? 0) * height;
    const w = Number(face.width ?? 0) * width;
    const h = Number(face.height ?? 0) * height;
    if (!(w > 0 && h > 0)) return;
    const color = multipleFaces ? "#ef4444" : "#22c55e";
    ctx.strokeStyle = color;
    ctx.strokeRect(x, y, w, h);
    const confidence = Number(face.confidence);
    const label = `Face ${index + 1}${
      Number.isFinite(confidence)
        ? ` ${Math.round(confidence * 100)}%`
        : ""
    }`;
    const labelWidth = ctx.measureText(label).width + fontSize * 0.6;
    const labelHeight = fontSize * 1.4;
    const labelY = Math.max(0, y - labelHeight);
    ctx.fillStyle = multipleFaces
      ? "rgba(239,68,68,0.9)"
      : "rgba(34,197,94,0.9)";
    ctx.fillRect(x, labelY, labelWidth, labelHeight);
    ctx.fillStyle = "#ffffff";
    ctx.fillText(label, x + fontSize * 0.3, labelY + fontSize * 1.05);
  });

  const lines: string[] = [];
  if (faceCount === 0) {
    lines.push("No face detected");
  } else if (multipleFaces) {
    lines.push(`Multiple faces: ${String(faceCount)}`);
  }
  const pose = observations.head_pose as
    | Record<string, unknown>
    | null
    | undefined;
  if (pose && typeof pose === "object") {
    const yaw = Number(pose.relative_yaw ?? pose.yaw);
    const pitch = Number(pose.relative_pitch ?? pose.pitch);
    if (Number.isFinite(yaw) || Number.isFinite(pitch)) {
      const yawLabel = Number.isFinite(yaw)
        ? `${Math.round(yaw)}°`
        : "?";
      const pitchLabel = Number.isFinite(pitch)
        ? `${Math.round(pitch)}°`
        : "?";
      const turned =
        Number.isFinite(yaw) && Math.abs(yaw) > HEAD_TURN_THRESHOLD_DEGREES;
      lines.push(
        `Head: ${turned ? "turned" : "facing screen"} (yaw ${yawLabel}, pitch ${pitchLabel})`
      );
    }
  }
  const gaze = observations.gaze as
    | { average?: { horizontal?: unknown } }
    | null
    | undefined;
  const horizontal = Number(gaze?.average?.horizontal);
  if (Number.isFinite(horizontal)) {
    const away = Math.abs(horizontal - 0.5) > GAZE_DEVIATION_THRESHOLD;
    lines.push(`Gaze: ${away ? "away from screen" : "on screen"}`);
  } else if (faceCount === 1) {
    lines.push("Gaze: unavailable");
  }
  const mouth = observations.mouth as
    | { openness?: unknown }
    | null
    | undefined;
  const openness = Number(mouth?.openness);
  if (Number.isFinite(openness)) {
    lines.push(`Mouth: ${openness > 0.5 ? "open" : "closed"}`);
  }

  if (!showDiagnostics || lines.length === 0) return;
  const lineHeight = fontSize * 1.5;
  const padding = fontSize * 0.6;
  const boxWidth =
    Math.max(...lines.map((line) => ctx.measureText(line).width)) +
    padding * 2;
  const boxHeight = lines.length * lineHeight + padding * 1.2;
  const boxX = padding;
  const boxY = Math.max(padding, height - boxHeight - padding);
  ctx.fillStyle = "rgba(15,23,42,0.75)";
  ctx.fillRect(boxX, boxY, boxWidth, boxHeight);
  ctx.fillStyle = "#ffffff";
  lines.forEach((line, index) => {
    ctx.fillText(
      line,
      boxX + padding,
      boxY + padding + lineHeight * (index + 0.8)
    );
  });
}

function cameraErrorMessage(error: unknown): string {
  const name = (error as { name?: string } | null)?.name;
  switch (name) {
    case "NotAllowedError":
    case "PermissionDeniedError":
      return "Camera permission was denied. Allow camera access in your browser, then restart the camera.";
    case "NotFoundError":
    case "DevicesNotFoundError":
      return "No camera was found. Connect a camera, then restart the camera.";
    case "NotReadableError":
    case "TrackStartError":
      return "The camera is in use by another app. Close the other app, then restart the camera.";
    case "NotSupportedError":
      return "Camera access is not supported in this browser.";
    default:
      return error instanceof Error && error.message
        ? error.message
        : "Camera access failed. Check your camera, then restart the camera.";
  }
}

function screenStatusMessage(status: string) {
  switch (status) {
    case "recording":
      return "Recording your screen.";
    case "denied":
      return "Permission was denied. Start screen recording to choose a screen.";
    case "unavailable":
      return "Not supported in this browser.";
    case "error":
      return "Could not start. Try again.";
    default:
      return "Not active.";
  }
}

function audioStatusMessage(status: string) {
  switch (status) {
    case "listening":
      return "Listening for voice or whispering.";
    case "denied":
      return "Microphone permission was denied.";
    case "unavailable":
      return "Not supported in this browser.";
    default:
      return "Not active.";
  }
}

function speakWarning(
  events: string[],
  lastSpokenAtRef: React.MutableRefObject<number>
) {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
  const nowMs = Date.now();
  if (nowMs - lastSpokenAtRef.current <= 4000) return;
  lastSpokenAtRef.current = nowMs;
  const utterance = new SpeechSynthesisUtterance(
    `Warning: ${events.map((e) => eventTypeLabel(e)).join(", ")}`
  );
  utterance.rate = 1.05;
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(utterance);
}

export function StudentSessionDetail({ sessionId }: { sessionId: string }) {
  const sharedMonitoring = useOptionalStudentExamMonitoring();
  const hasSharedMonitoring = Boolean(sharedMonitoring);
  const queryClient = useQueryClient();
  const query = useExamSession(sessionId);
  const [participantOverride, setParticipant] = useState<Participant | null>(
    null
  );
  const [joinError, setJoinError] = useState<string | null>(null);
  const [storedMonitoring, setMonitoring] =
    useState<StudentMonitoringSession | null>(null);
  const [monitoringError, setMonitoringError] = useState<string | null>(null);
  const [confirmStop, setConfirmStop] = useState(false);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [lastObservations, setLastObservations] = useState<Record<
    string,
    unknown
  > | null>(null);
  const [recentDetections, setRecentDetections] = useState<
    Array<{ id: string; time: string; events: string[]; snapshot?: string }>
  >([]);
  const [voiceAlerts, setVoiceAlerts] = useState(true);
  const voiceAlertsRef = useRef(true);
  const lastSpokenAtRef = useRef(0);
  const [noticeAckOverride, setNoticeAckOverride] = useState(false);
  const [noticeAckError, setNoticeAckError] = useState<string | null>(null);
  const [quickStarting, setQuickStarting] = useState(false);
  const attemptLinkRef = useRef<HTMLAnchorElement>(null);
  const [capturing, setCapturing] = useState(false);
  const [screenStatus, setScreenStatus] = useState<
    "idle" | "recording" | "denied" | "unavailable" | "error"
  >("idle");
  const [screenSurfaceError, setScreenSurfaceError] = useState<string | null>(
    null
  );
  const [audioStatus, setAudioStatus] = useState<
    "idle" | "listening" | "denied" | "unavailable"
  >("idle");
  const monitoringIdRef = useRef<string | null>(null);
  const screenStreamRef = useRef<MediaStream | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const recordingQueueRef = useRef<Blob[]>([]);
  const recordingUploadingRef = useRef(false);
  const audioStreamRef = useRef<MediaStream | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const audioIntervalRef = useRef<ReturnType<typeof setInterval> | null>(
    null
  );

  const noticeQuery = useQuery({
    queryKey: ["student", "monitoring-notice", sessionId],
    queryFn: () => monitoringApi.getNoticeAcknowledgement(sessionId),
  });
  const contextQuery = useStudentExamContext(sessionId);
  const context = contextQuery.data;
  const participationQuery = useQuery({
    queryKey: ["student", "participation", sessionId],
    queryFn: () => examSessionsApi.myParticipation(sessionId),
    retry: false,
  });
  const participant =
    participantOverride ?? participationQuery.data ?? null;
  // The student-safe monitoring list has no participant id. The student
  // context is the authoritative link between this session and its monitoring
  // session, so a reload still finds an active or finished monitoring session.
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
  // Server student-context is authoritative once it describes the same
  // monitoring record. The local copy covers the moment right after a start
  // request, before the context query refreshes.
  const monitoring =
    monitoringFromContext &&
    (!storedMonitoring ||
      monitoringFromContext.id === storedMonitoring.id)
      ? monitoringFromContext
      : storedMonitoring ?? monitoringFromContext;
  const noticeAcknowledged =
    noticeAckOverride ||
    (noticeQuery.data?.acknowledged ?? false) ||
    (context?.monitoring_notice.acknowledged ?? false);
  const noticeLoading = noticeQuery.isLoading && !context;
  const noticeError =
    noticeAckError ??
    (noticeQuery.isError && !context
      ? getApiErrorMessage(noticeQuery.error)
      : null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const overlayCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const intervalRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const retryTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const inFlightRef = useRef(false);
  const expectedStopRef = useRef(false);
  const cameraStartingRef = useRef(false);
  const captureActiveRef = useRef(false);
  const unmountedRef = useRef(false);
  const retryCountRef = useRef(0);
  const trackEndedHandlerRef = useRef<(() => void) | null>(null);
  const [cameraStatus, setCameraStatus] = useState<
    "idle" | "starting" | "ready" | "disconnected" | "error"
  >("idle");
  const [networkStatus, setNetworkStatus] = useState<
    "idle" | "uploading" | "reconnecting" | "recovered" | "unavailable"
  >("idle");
  const [sessionEnded, setSessionEnded] = useState(false);
  const [tabSwitchCount, setTabSwitchCount] = useState(0);
  const [tabSwitchWarning, setTabSwitchWarning] =
    useState<string | null>(null);
  const [examLocked, setExamLocked] = useState(false);

  const TARGET_CAPTURE_INTERVAL_MS = 1000;
  const MIN_CAPTURE_DELAY_MS = 50;
  const MAX_METRIC_SAMPLES = 50;
  const captureMetricsRef = useRef({
    intervals: [] as number[],
    encodeDurations: [] as number[],
    uploadDurations: [] as number[],
    successfulUploads: 0,
    failedUploads: 0,
    droppedFrames: 0,
    consecutiveRetries: 0,
  });
  const lastCaptureStartRef = useRef<number | null>(null);

  const [joinCode, setJoinCode] = useState("");
  const joinMutation = useMutation({
    mutationFn: () =>
      examSessionsApi.join(sessionId, joinCode.trim() || undefined),
    onSuccess: (data) => {
      setParticipant(data);
      setJoinError(null);
      toast.success("Joined exam session.");
      void queryClient.invalidateQueries({
        queryKey: studentExamSessionsQueryKeys.all,
      });
      void queryClient.invalidateQueries({
        queryKey: ["student", "participation", sessionId],
      });
      void queryClient.invalidateQueries({
        queryKey: studentExamSessionsQueryKeys.context(sessionId),
      });
    },
    onError: (error) => {
      const message = getApiErrorMessage(error);
      setJoinError(message);
      toast.error(message);
      void queryClient.invalidateQueries({
        queryKey: studentExamSessionsQueryKeys.context(sessionId),
      });
    },
  });

  const submitMutation = useMutation({
    mutationFn: () => examSessionsApi.submit(sessionId),
    onSuccess: (data) => {
      setParticipant(data);
      toast.success("Exam session submitted.");
      void queryClient.invalidateQueries({
        queryKey: studentExamSessionsQueryKeys.all,
      });
      void queryClient.invalidateQueries({
        queryKey: ["student", "participation", sessionId],
      });
      void queryClient.invalidateQueries({
        queryKey: studentExamSessionsQueryKeys.context(sessionId),
      });
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error));
      void queryClient.invalidateQueries({
        queryKey: studentExamSessionsQueryKeys.context(sessionId),
      });
    },
  });

  const startMonitoringMutation = useMutation({
    mutationFn: () => monitoringApi.start(sessionId),
    onSuccess: (data) => {
      setMonitoring(data.monitoring_session);
      sharedMonitoring?.setStoredMonitoring(data.monitoring_session);
      setMonitoringError(null);
      toast.success("Monitoring session ready.");
      void queryClient.invalidateQueries({
        queryKey: studentMonitoringQueryKeys.all,
      });
      void queryClient.invalidateQueries({
        queryKey: studentExamSessionsQueryKeys.context(sessionId),
      });
    },
    onError: (error) => {
      const message = getApiErrorMessage(error);
      setMonitoringError(message);
      toast.error(message);
      void queryClient.invalidateQueries({
        queryKey: studentExamSessionsQueryKeys.context(sessionId),
      });
    },
  });

  const stopMonitoringMutation = useMutation({
    mutationFn: () => monitoringApi.stop(monitoring!.id),
    onSuccess: (data) => {
      setMonitoring(data.monitoring_session);
      sharedMonitoring?.setStoredMonitoring(data.monitoring_session);
      toast.success("Monitoring stopped.");
      setConfirmStop(false);
      void queryClient.invalidateQueries({
        queryKey: studentMonitoringQueryKeys.all,
      });
      void queryClient.invalidateQueries({
        queryKey: studentExamSessionsQueryKeys.context(sessionId),
      });
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error));
      setConfirmStop(false);
      void queryClient.invalidateQueries({
        queryKey: studentExamSessionsQueryKeys.context(sessionId),
      });
    },
  });

  const flushRecordingQueue = async () => {
    if (recordingUploadingRef.current) return;
    recordingUploadingRef.current = true;
    try {
      while (recordingQueueRef.current.length > 0) {
        const id = monitoringIdRef.current;
        if (!id) {
          recordingQueueRef.current = [];
          break;
        }
        const chunk = recordingQueueRef.current[0];
        try {
          await monitoringApi.uploadScreenRecordingChunk(id, chunk);
        } catch {
          // Drop the chunk if the backend rejects it.
        }
        recordingQueueRef.current.shift();
      }
    } finally {
      recordingUploadingRef.current = false;
    }
  };

  const stopScreenRecording = () => {
    const stream = screenStreamRef.current;
    screenStreamRef.current = null;
    const recorder = recorderRef.current;
    recorderRef.current = null;
    if (recorder && recorder.state !== "inactive") {
      try {
        recorder.stop();
      } catch {
        // ignore stop errors
      }
    }
    if (stream) {
      stream.getTracks().forEach((track) => track.stop());
    }
    setScreenStatus("idle");
  };

  const startScreenRecording = async () => {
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
      const stream = await navigator.mediaDevices.getDisplayMedia({
        video: { displaySurface: "monitor" } as MediaTrackConstraints,
        audio: false,
      });
      if (unmountedRef.current || !captureActiveRef.current) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      const [primaryTrack] = stream.getVideoTracks();
      const displaySurface = (
        primaryTrack?.getSettings?.() as { displaySurface?: string } | undefined
      )?.displaySurface;
      if (displaySurface && displaySurface !== "monitor") {
        stream.getTracks().forEach((track) => track.stop());
        setScreenStatus("error");
        setScreenSurfaceError(
          "Please share your entire screen, not a single tab or window."
        );
        return;
      }
      screenStreamRef.current = stream;
      let recorder: MediaRecorder;
      if (MediaRecorder.isTypeSupported("video/webm;codecs=vp8")) {
        recorder = new MediaRecorder(stream, {
          mimeType: "video/webm;codecs=vp8",
        });
      } else {
        recorder = new MediaRecorder(stream);
      }
      recorderRef.current = recorder;
      recorder.ondataavailable = (event) => {
        if (event.data && event.data.size > 0) {
          recordingQueueRef.current.push(event.data);
          void flushRecordingQueue();
        }
      };
      stream.getVideoTracks().forEach((track) => {
        track.addEventListener("ended", () => {
          if (screenStreamRef.current === stream) {
            stopScreenRecording();
          }
        });
      });
      recorder.start(5000);
      setScreenStatus("recording");
    } catch (error) {
      const name = (error as { name?: string } | null)?.name;
      setScreenStatus(
        name === "NotAllowedError" || name === "AbortError"
          ? "denied"
          : "error"
      );
    }
  };

  const stopAudioDetection = () => {
    if (audioIntervalRef.current) {
      clearInterval(audioIntervalRef.current);
      audioIntervalRef.current = null;
    }
    const stream = audioStreamRef.current;
    audioStreamRef.current = null;
    if (stream) {
      stream.getTracks().forEach((track) => track.stop());
    }
    const context = audioContextRef.current;
    audioContextRef.current = null;
    if (context) {
      void context.close().catch(() => {});
    }
    setAudioStatus("idle");
  };

  const startAudioDetection = async () => {
    if (audioStreamRef.current) return;
    if (
      !navigator.mediaDevices?.getUserMedia ||
      typeof AudioContext === "undefined"
    ) {
      setAudioStatus("unavailable");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (unmountedRef.current || !captureActiveRef.current) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      audioStreamRef.current = stream;
      const context = new AudioContext();
      audioContextRef.current = context;
      const source = context.createMediaStreamSource(stream);
      const analyser = context.createAnalyser();
      analyser.fftSize = 1024;
      source.connect(analyser);
      const samples = new Uint8Array(new ArrayBuffer(analyser.fftSize));
      audioIntervalRef.current = setInterval(() => {
        const id = monitoringIdRef.current;
        if (!id) return;
        analyser.getByteTimeDomainData(samples);
        let sum = 0;
        for (let i = 0; i < samples.length; i += 1) {
          const value = (samples[i] - 128) / 128;
          sum += value * value;
        }
        const rms = Math.sqrt(sum / samples.length);
        const level = Math.min(1, Math.round(rms * 100) / 100);
        if (level > 0.02) {
          void monitoringApi
            .submitAudio(id, level)
            .then((result) => {
              if (
                result.recorded_events.length > 0 &&
                voiceAlertsRef.current
              ) {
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
  };

  const stopCaptureLoop = () => {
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
  };

  const stopCamera = (expected = true) => {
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
    const overlay = overlayCanvasRef.current;
    const overlayCtx = overlay?.getContext("2d");
    if (overlay && overlayCtx) {
      overlayCtx.clearRect(0, 0, overlay.width, overlay.height);
    }
    setCapturing(false);
    if (expected) {
      setCameraStatus((prev) =>
        prev === "disconnected" ? prev : "idle"
      );
    }
  };

  const scheduleNextCapture = (delayMs: number) => {
    if (!streamRef.current || unmountedRef.current || !captureActiveRef.current) return;
    if (intervalRef.current) clearTimeout(intervalRef.current);
    intervalRef.current = setTimeout(() => {
      if (unmountedRef.current || !captureActiveRef.current) return;
      void captureFrame();
    }, delayMs);
  };

  const pushMetric = (list: number[], value: number) => {
    list.push(value);
    if (list.length > MAX_METRIC_SAMPLES) {
      list.shift();
    }
  };

  /* eslint-disable react-hooks/purity */
  const captureFrame = async () => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (unmountedRef.current || !captureActiveRef.current) return;
    if (!video || !canvas || !monitoring || !streamRef.current) return;
    if (inFlightRef.current) {
      captureMetricsRef.current.droppedFrames += 1;
      scheduleNextCapture(TARGET_CAPTURE_INTERVAL_MS);
      return;
    }
    if (video.readyState < 2) {
      scheduleNextCapture(400);
      return;
    }
    inFlightRef.current = true;
    let nextDelay = TARGET_CAPTURE_INTERVAL_MS;
    const frameStart = performance.now();
    if (lastCaptureStartRef.current !== null) {
      pushMetric(
        captureMetricsRef.current.intervals,
        frameStart - lastCaptureStartRef.current
      );
    }
    lastCaptureStartRef.current = frameStart;
    setNetworkStatus("uploading");
    try {
      const width = video.videoWidth || 640;
      const height = video.videoHeight || 480;
      canvas.width = width;
      canvas.height = height;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.drawImage(video, 0, 0, width, height);
      const encodeStart = performance.now();
      const blob = await new Promise<Blob | null>((resolve) =>
        canvas.toBlob(resolve, "image/jpeg", 0.7)
      );
      pushMetric(
        captureMetricsRef.current.encodeDurations,
        performance.now() - encodeStart
      );
      if (!blob || unmountedRef.current) return;
      const uploadStart = performance.now();
      const result = await monitoringApi.submitFrame(monitoring.id, blob);
      pushMetric(
        captureMetricsRef.current.uploadDurations,
        performance.now() - uploadStart
      );
      if (unmountedRef.current) return;
      retryCountRef.current = 0;
      captureMetricsRef.current.consecutiveRetries = 0;
      captureMetricsRef.current.successfulUploads += 1;
      setNetworkStatus((prev) => {
        if (prev === "reconnecting" || prev === "unavailable") {
          window.setTimeout(() => setNetworkStatus("idle"), 1500);
          return "recovered";
        }
        return "idle";
      });
      setLastObservations(result);
      drawDetectionOverlay(overlayCanvasRef.current, result, width, height);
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
        setMonitoring((prev) =>
          prev
            ? {
                ...prev,
                calibration_status: isCalibrated ? "calibrated" : "collecting",
                status: isCalibrated ? "monitoring" : "calibrating",
              }
            : prev
        );
      }
    } catch (error) {
      const apiError = error as { status?: number; message?: string };
      const status = apiError?.status ?? 0;
      const message = getApiErrorMessage(error);
      captureMetricsRef.current.failedUploads += 1;
      const sessionInactive =
        status === 404 ||
        status === 409 ||
        status === 410 ||
        status === 403;
      if (sessionInactive) {
        setSessionEnded(true);
        setCameraError(message);
        setCameraStatus("error");
        stopCamera(true);
        return;
      }
      const retryable =
        status === 0 || status === 429 || (status >= 500 && status < 600);
      if (retryable) {
        retryCountRef.current += 1;
        captureMetricsRef.current.consecutiveRetries = retryCountRef.current;
        if (retryCountRef.current > 5) {
          retryCountRef.current = 0;
          setNetworkStatus("unavailable");
          setCameraError("Network temporarily unavailable.");
          scheduleNextCapture(5000);
          return;
        }
        setNetworkStatus("reconnecting");
        const retryAfter = (error as { retryAfter?: string | null })
          ?.retryAfter;
        let delay = 1000 * Math.pow(2, retryCountRef.current - 1);
        if (delay > 30000) delay = 30000;
        if (retryAfter) {
          const seconds = Number(retryAfter);
          if (!Number.isNaN(seconds) && seconds > 0) {
            delay = Math.min(seconds * 1000, 30000);
          }
        }
        scheduleNextCapture(delay);
        return;
      }
      setCameraError(message);
      setNetworkStatus("unavailable");
      scheduleNextCapture(2000);
    } finally {
      inFlightRef.current = false;
      if (
        !unmountedRef.current &&
        captureActiveRef.current &&
        !sessionEnded &&
        !retryTimerRef.current
      ) {
        const elapsed = performance.now() - frameStart;
        const target = nextDelay;
        const delay = Math.max(
          MIN_CAPTURE_DELAY_MS,
          target - elapsed
        );
        scheduleNextCapture(delay);
      }
    }
  };

  /* eslint-enable react-hooks/purity */
  const handleTrackEnded = () => {
    if (expectedStopRef.current || unmountedRef.current) return;
    stopCamera(false);
    setCameraStatus("disconnected");
    setCameraError("Camera disconnected.");
  };

  const startCamera = async () => {
    if (unmountedRef.current) return;
    if (streamRef.current || cameraStartingRef.current) return;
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
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { width: 640, height: 480 },
      });
      if (unmountedRef.current) {
        stream.getTracks().forEach((track) => track.stop());
        cameraStartingRef.current = false;
        return;
      }
      streamRef.current = stream;
      trackEndedHandlerRef.current = handleTrackEnded;
      stream.getVideoTracks().forEach((track) => {
        track.addEventListener("ended", handleTrackEnded);
      });
      if (videoRef.current) videoRef.current.srcObject = stream;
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
    monitoringIdRef.current = monitoring?.id ?? null;
  }, [monitoring?.id]);


  useEffect(() => {
    unmountedRef.current = false;
    return () => {
      unmountedRef.current = true;
      if (!hasSharedMonitoring) {
        stopCamera(true);
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hasSharedMonitoring]);

  useEffect(() => {
    if (!sharedMonitoring || !videoRef.current) return;
    videoRef.current.srcObject = sharedMonitoring.stream;
  }, [sharedMonitoring, sharedMonitoring?.stream]);

  // Prevent leaving the exam screen while monitoring is active.
  useEffect(() => {
    const active =
      monitoring?.status === "connecting" ||
      monitoring?.status === "calibrating" ||
      monitoring?.status === "monitoring";
    if (!active || !monitoring?.id) return;

    const monitoringId = monitoring.id;
    let wasHidden = false;

    const recordEvent = (eventType: "TAB_SWITCH" | "WINDOW_BLUR" | "FOCUS_LOSS") => {
      setTabSwitchCount((prev) => prev + 1);
      setTabSwitchWarning(
        "You left the exam screen. Stay on this page during the exam."
      );
      setExamLocked(true);
      void monitoringApi
        .recordClientEvent(
          monitoringId,
          eventType,
          eventType === "TAB_SWITCH"
            ? "Student switched browser tabs or hid the exam window."
            : eventType === "WINDOW_BLUR"
              ? "Exam window lost focus."
              : "Exam window lost focus."
        )
        .catch(() => {});
    };

    const requestLock = () => {
      try {
        if (document.fullscreenElement == null && document.documentElement.requestFullscreen) {
          void document.documentElement.requestFullscreen().catch(() => {});
        }
      } catch {
        // ignore
      }
      try {
        window.focus();
      } catch {
        // ignore
      }
    };

    const handleVisibility = () => {
      if (document.hidden) {
        wasHidden = true;
        recordEvent("TAB_SWITCH");
      } else if (wasHidden) {
        wasHidden = false;
        // Force the exam back into view when the student returns.
        requestLock();
      }
    };
    const handleBlur = () => {
      if (document.hasFocus && !document.hasFocus()) {
        recordEvent("WINDOW_BLUR");
      }
    };
    const handleFocus = () => {
      requestLock();
    };
    const handleBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    const handleContextMenu = (event: MouseEvent) => {
      event.preventDefault();
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      // Block shortcuts that open new tabs/windows or leave the page.
      const key = event.key.toLowerCase();
      const ctrlOrCmd = event.ctrlKey || event.metaKey;
      const blocked =
        (ctrlOrCmd && ["t", "n", "w", "l", "r"].includes(key)) ||
        (ctrlOrCmd && event.shiftKey && key === "t") ||
        key === "f11" ||
        (event.altKey && key === "f4") ||
        (ctrlOrCmd && key === "tab");
      if (blocked) {
        event.preventDefault();
        event.stopPropagation();
        recordEvent("FOCUS_LOSS");
      }
    };

    document.addEventListener("visibilitychange", handleVisibility);
    window.addEventListener("blur", handleBlur);
    window.addEventListener("focus", handleFocus);
    window.addEventListener("beforeunload", handleBeforeUnload);
    document.addEventListener("contextmenu", handleContextMenu);
    document.addEventListener("keydown", handleKeyDown, true);

    // Lock the screen to fullscreen on start.
    requestLock();

    return () => {
      document.removeEventListener("visibilitychange", handleVisibility);
      window.removeEventListener("blur", handleBlur);
      window.removeEventListener("focus", handleFocus);
      window.removeEventListener("beforeunload", handleBeforeUnload);
      document.removeEventListener("contextmenu", handleContextMenu);
      document.removeEventListener("keydown", handleKeyDown, true);
    };
  }, [monitoring?.status, monitoring?.id]);

  useEffect(() => {
    const active =
      monitoring?.status === "connecting" ||
      monitoring?.status === "calibrating" ||
      monitoring?.status === "monitoring";
    const isTerminal =
      query.data?.status === "finished" ||
      query.data?.status === "cancelled";
    if (hasSharedMonitoring) return;
    if (active && !streamRef.current && !isTerminal) {
      void startCamera();
    }
    if (!active && streamRef.current) {
      stopCamera(true);
    }
    if (!active) {
      const timer = setTimeout(() => {
        setExamLocked(false);
        setTabSwitchWarning(null);
        setNetworkStatus("idle");
      }, 0);
      return () => clearTimeout(timer);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [monitoring?.status, query.data?.status]);

  useEffect(() => {
    if (!quickStarting || !contextQuery.data?.actions.can_start_attempt) return;
    try {
      window.sessionStorage.setItem(`kit-exam:autostart:${sessionId}`, "1");
    } catch {
      // Ignore storage errors.
    }
    attemptLinkRef.current?.click();
  }, [quickStarting, contextQuery.data?.actions.can_start_attempt, sessionId]);

  const backButton = (
    <Button asChild variant="secondary" size="sm">
      <Link href="/student/exams">
        <ArrowLeft className="mr-2 h-4 w-4" aria-hidden="true" />
        Back to my exams
      </Link>
    </Button>
  );

  if (query.isLoading) {
    return (
      <div className="space-y-4">
        {backButton}
        <LoadingState label="Loading exam session…" />
      </div>
    );
  }

  if (query.isError || !query.data) {
    return (
      <div className="space-y-4">
        {backButton}
        <ErrorState
          message={
            query.isError
              ? getApiErrorMessage(query.error)
              : "Exam session not found."
          }
          onRetry={() => void query.refetch()}
        />
      </div>
    );
  }

  const session = query.data;
  const examTitle = context?.exam.title?.trim() || "Exam session";
  const instructions = context?.exam.instructions?.trim() || null;
  const durationMinutes = context?.exam.duration_minutes ?? 0;
  const noticeVersion = context?.monitoring_notice.notice_version ?? "1";
  const terminal =
    session.status === "finished" || session.status === "cancelled";
  const busy =
    joinMutation.isPending ||
    submitMutation.isPending ||
    startMonitoringMutation.isPending ||
    stopMonitoringMutation.isPending;

  const participationLoading = participationQuery.isLoading;
  const joinStatus =
    participant?.join_status ??
    context?.participation.join_status ??
    "invited";
  const submittedAt =
    participant?.submitted_at ??
    context?.participation.submitted_at ??
    null;
  const joinedAt =
    participant?.joined_at ?? context?.participation.joined_at ?? null;
  // The backend student-context endpoint is the source of truth for action
  // eligibility. The previous state checks remain only as a fallback when the
  // context response is not available yet.
  const canJoin = context
    ? context.actions.can_join
    : !terminal &&
      !participationLoading &&
      joinStatus === "invited" &&
      session.status === "running";
  const canSubmit = context
    ? context.actions.can_submit
    : !terminal &&
      !participationLoading &&
      (joinStatus === "joined" || joinStatus === "submitted") &&
      session.status === "running";
  const monitoringActive =
    monitoring?.status === "connecting" ||
    monitoring?.status === "calibrating" ||
    monitoring?.status === "monitoring";
  const canStartMonitoring = context
    ? context.actions.can_start_monitoring ||
      context.actions.can_restart_monitoring
    : !terminal &&
      (monitoringActive ||
        (session.status === "running" && noticeAcknowledged));
  const retryMonitoring = Boolean(
    context?.actions.can_restart_monitoring
  ) && !monitoringActive;
  const startDisabled =
    busy ||
    !canStartMonitoring ||
    (context
      ? false
      : !noticeAcknowledged || session.status !== "running");
  const noticeDisabled = noticeLoading
    ? true
    : context
      ? !context.actions.can_acknowledge_notice
      : noticeAcknowledged || terminal;
  const showSubmitButton =
    !terminal && (joinStatus === "joined" || joinStatus === "submitted");
  const submitDisabled =
    busy || joinStatus === "submitted" || !canSubmit;
  // Attempt navigation uses only backend-provided eligibility/workflow state.
  const attemptLink = context?.attempt
    ? context.attempt.status === "in_progress"
      ? context.actions.can_start_attempt
        ? { label: "Resume exam", primary: true }
        : null
      : { label: "View exam attempt", primary: false }
    : context?.actions.can_start_attempt
      ? { label: "Start exam", primary: true }
      : null;
  const attemptHref = `/student/exams/${sessionId}/attempt`;
  const markAttemptAutoStart = () => {
    if (typeof window !== "undefined" && attemptLink?.primary) {
      try {
        window.sessionStorage.setItem(`kit-exam:autostart:${sessionId}`, "1");
      } catch {
        // Ignore storage errors.
      }
    }
  };

  const handleQuickStart = async () => {
    setNoticeAckError(null);
    setJoinError(null);
    setMonitoringError(null);
    setQuickStarting(true);
    try {
      if (!noticeAcknowledged) {
        await monitoringApi.acknowledgeNotice(sessionId, "1");
        setNoticeAckOverride(true);
      }
      if (joinStatus !== "joined") {
        await joinMutation.mutateAsync();
      }
      if (!monitoringActive) {
        await startMonitoringMutation.mutateAsync();
      }
      void queryClient.invalidateQueries({
        queryKey: studentExamSessionsQueryKeys.context(sessionId),
      });
    } catch {
      setQuickStarting(false);
    }
  };
  const effectiveCapturing = sharedMonitoring
    ? sharedMonitoring.capturing
    : capturing;
  const effectiveCameraStatus = sharedMonitoring
    ? sharedMonitoring.cameraStatus
    : cameraStatus;
  const effectiveCameraError = sharedMonitoring
    ? sharedMonitoring.cameraError
    : cameraError;
  const effectiveScreenStatus = sharedMonitoring
    ? sharedMonitoring.screenStatus
    : screenStatus;
  const effectiveScreenSurfaceError = sharedMonitoring
    ? sharedMonitoring.screenSurfaceError
    : screenSurfaceError;
  const effectiveAudioStatus = sharedMonitoring
    ? sharedMonitoring.audioStatus
    : audioStatus;
  const effectiveNetworkStatus = sharedMonitoring
    ? sharedMonitoring.networkStatus
    : networkStatus;
  const effectiveLastObservations = sharedMonitoring
    ? sharedMonitoring.lastObservations
    : lastObservations;
  const effectiveRecentDetections = sharedMonitoring
    ? sharedMonitoring.recentDetections
    : recentDetections;
  const effectiveVoiceAlerts = sharedMonitoring
    ? sharedMonitoring.voiceAlerts
    : voiceAlerts;
  const effectiveStartCamera = sharedMonitoring
    ? sharedMonitoring.startCamera
    : startCamera;
  const effectiveStartScreenRecording = sharedMonitoring
    ? sharedMonitoring.startScreenRecording
    : startScreenRecording;

  const monitoringServiceAvailable: boolean | null =
    monitoringActive || effectiveNetworkStatus === "recovered"
      ? true
      : monitoringError ||
          monitoring?.status === "failed" ||
          effectiveNetworkStatus === "unavailable" ||
          effectiveNetworkStatus === "reconnecting"
        ? false
        : null;
  const calibrationProgress = sharedMonitoring
    ? sharedMonitoring.calibrationProgress
    : (() => {
        const calibration = effectiveLastObservations?.calibration;
        if (!calibration || typeof calibration !== "object") return null;
        const record = calibration as Record<string, unknown>;
        const samples = Number(record.samples ?? 0);
        const required = Number(record.required ?? 0);
        if (!(required > 0)) return null;
        return {
          samples,
          required,
          calibrated: record.calibrated === true || samples >= required,
        };
      })();
  const readinessNotice = (() => {
    const readiness = context?.monitoring.readiness;
    if (!readiness || terminal || joinStatus === "submitted") return null;
    switch (readiness) {
      case "not_running":
        return {
          tone: "info" as const,
          title: "Waiting for the session to start",
          detail:
            "You can read and acknowledge the notice now. Join and start monitoring after the administrator starts the session.",
        };
      case "awaiting_notice":
        return {
          tone: "warning" as const,
          title: "Notice acknowledgement required",
          detail: "Read and acknowledge the monitoring notice to continue.",
        };
      case "awaiting_join":
        return {
          tone: "info" as const,
          title: "Waiting for you to join",
          detail: "Join the exam session to continue.",
        };
      case "ready":
        return {
          tone: "success" as const,
          title: "Ready to start monitoring",
          detail:
            "When you are ready, start monitoring. Your camera preview appears on this page.",
        };
      case "starting":
        return {
          tone: "info" as const,
          title: "Monitoring starting",
          detail: "Camera preparation is in progress. Stay on this page.",
        };
      case "active":
        return {
          tone: "success" as const,
          title: "Monitoring active",
          detail: "Camera checks are running while you take the exam.",
        };
      case "needs_attention":
        return {
          tone: "warning" as const,
          title: "Retry available",
          detail:
            "Monitoring stopped or needs attention. Use Retry monitoring when you are ready.",
        };
      case "completed":
        return {
          tone: "success" as const,
          title: "Monitoring completed",
          detail:
            "No more monitoring steps are needed. Submit your session when you finish.",
        };
      default:
        return null;
    }
  })();
  const workflowSteps = [
    {
      label: "Acknowledge notice",
      caption: "Read and confirm the notice",
      done: noticeAcknowledged,
    },
    {
      label: "Join session",
      caption: "Join when the session is running",
      done: joinStatus === "joined" || joinStatus === "submitted",
    },
    {
      label: "Start monitoring",
      caption: "Turn on camera checks",
      done:
        monitoring?.status === "monitoring" ||
        monitoring?.status === "ended" ||
        joinStatus === "submitted",
    },
    {
      label: "Submit session",
      caption: "Send your exam when you finish",
      done: joinStatus === "submitted",
    },
  ];

  return (
    <div className="space-y-7">
      {examLocked && !terminal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4">
          <div className="w-full max-w-md rounded-xl border border-border bg-surface p-6 text-center shadow-pop">
            <h2 className="text-lg font-semibold text-foreground">
              Return to the exam screen
            </h2>
            <p className="mt-2 text-sm leading-6 text-secondary">
              You left the exam screen. Stay on this page for the whole exam.
              This action was recorded.
            </p>
            <Button
              className="mt-4"
              onClick={() => {
                setExamLocked(false);
                void (async () => {
                  try {
                    if (document.documentElement.requestFullscreen) {
                      await document.documentElement.requestFullscreen();
                    }
                  } catch {
                    // ignore
                  }
                })();
              }}
            >
              I am back on the exam screen
            </Button>
          </div>
        </div>
      )}

      <PageHeader
        back={backButton}
        title={examTitle}
        description={formatScheduleRange(
          session.scheduled_start,
          session.scheduled_end
        )}
        actions={<SessionStatusBadge status={session.status} />}
      />

      {terminal ? (
        <AlertMessage>
          This session is {examSessionStatusLabel(session.status).toLowerCase()}.
          No further actions are available.
        </AlertMessage>
      ) : null}

      {!terminal && tabSwitchWarning && (
        <AlertMessage tone="danger" role="alert">
          {tabSwitchWarning} (Recorded {tabSwitchCount} time
          {tabSwitchCount === 1 ? "" : "s"}.)
        </AlertMessage>
      )}

      {!terminal && <WorkflowProgress steps={workflowSteps} />}

      {!terminal &&
        joinStatus !== "submitted" &&
        !attemptLink?.primary &&
        session.status === "running" && (
          <section
            aria-label="Express check-in"
            className={`${studentSurfaceClass} border-primary/40 bg-primary-soft/25 p-5 sm:p-6`}
          >
            <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0 space-y-1">
                <h2 className="text-base font-semibold text-foreground">
                  Quick check-in &amp; enter exam
                </h2>
                <p className="text-sm text-secondary">
                  {!noticeAcknowledged || joinStatus !== "joined" || !monitoringActive
                    ? "Acknowledge the monitoring notice, join the session, and turn on your camera in one step."
                    : "Camera is active — completing calibration so your exam opens automatically."}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2 shrink-0">
                {canJoin && context?.session.requires_join_code && (
                  <input
                    type="text"
                    value={joinCode}
                    onChange={(e) => setJoinCode(e.target.value)}
                    placeholder="Join code"
                    aria-label="Quick exam join code"
                    className="h-9 w-32 rounded-md border border-border bg-surface px-3 text-sm text-foreground placeholder:text-secondary focus:border-primary focus:outline-none"
                  />
                )}
                {(!noticeAcknowledged || joinStatus !== "joined" || !monitoringActive) && (
                  <Button
                    type="button"
                    size="md"
                    onClick={() => void handleQuickStart()}
                    disabled={
                      quickStarting ||
                      busy ||
                      (canJoin &&
                        Boolean(context?.session.requires_join_code) &&
                        joinCode.trim().length === 0)
                    }
                  >
                    <Play className="mr-2 h-4 w-4" aria-hidden="true" />
                    {quickStarting
                      ? "Setting up exam…"
                      : "Enter exam now"}
                  </Button>
                )}
              </div>
            </div>
          </section>
        )}

      {!terminal && attemptLink?.primary && (
        <section
          aria-label="Exam ready"
          className={`${studentSurfaceClass} border-success/40 bg-success/5 p-5 sm:p-6`}
        >
          <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-3">
              <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-success/15 text-success">
                <CheckCircle2 className="h-5 w-5" aria-hidden="true" />
              </span>
              <div>
                <h2 className="text-base font-semibold text-foreground">
                  Your exam questions are ready
                </h2>
                <p className="mt-0.5 text-sm text-secondary">
                  Camera and monitoring stay active while you answer the exam
                  questions.
                </p>
              </div>
            </div>
            <Button asChild size="md" className="shrink-0">
              <Link
                ref={attemptLinkRef}
                href={attemptHref}
                aria-label="Open exam questions"
                onClick={markAttemptAutoStart}
              >
                Open exam questions
                <ArrowRight className="ml-2 h-4 w-4" aria-hidden="true" />
              </Link>
            </Button>
          </div>
        </section>
      )}

      {readinessNotice && (
        <AlertMessage
          tone={readinessNotice.tone}
          role="status"
          title={readinessNotice.title}
        >
          {readinessNotice.detail}
        </AlertMessage>
      )}

      <div className="space-y-5">
        {!terminal && (
          <section
            aria-labelledby="notice-title"
            className={`${studentSurfaceClass} ${
              !noticeAcknowledged
                ? "border-primary/50 ring-2 ring-primary/15"
                : "border-success/30"
            }`}
          >
            <div className="border-b border-border px-5 py-4 sm:px-6">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span
                    className={`rounded-md px-2 py-0.5 text-[11px] font-semibold ${
                      noticeAcknowledged
                        ? "bg-success/15 text-success-strong"
                        : "bg-primary-soft text-primary"
                    }`}
                  >
                    {noticeAcknowledged ? "Step 1 ✓" : "Step 1"}
                  </span>
                  <h2
                    id="notice-title"
                    className="text-section-title text-foreground"
                  >
                    Monitoring notice
                  </h2>
                  <StatusBadge tone="neutral" dot={false}>
                    Version {noticeVersion}
                  </StatusBadge>
                </div>
                {noticeAcknowledged && (
                  <StatusBadge tone="success">Acknowledged</StatusBadge>
                )}
              </div>
              <p className="mt-0.5 text-description text-secondary">
                Read and acknowledge this notice before monitoring starts.
              </p>
            </div>
            <div className="space-y-4 p-5 text-sm leading-6 text-secondary sm:p-6">
              {!noticeAcknowledged && (
                <p className="rounded-lg bg-background/60 p-4">
                  Monitoring is used to support exam integrity. Your browser
                  camera is accessed only after you start monitoring. Frames are
                  processed in memory and are not stored as raw images.
                  Observations such as face count, head position, gaze, mouth
                  movement, prohibited objects, and loud voice or whispering may
                  be recorded. Screenshots of your screen are recorded as a video
                  and stored for supervisor review. Authorized supervisors and
                  administrators can access monitoring records. Automated
                  observations are not proof of misconduct; supervisor review is
                  a separate human process. Retention policy and support/dispute
                  procedures are not yet provided by the institution.
                </p>
              )}
              {noticeError && (
                <AlertMessage tone="danger" role="alert">
                  {noticeError}
                </AlertMessage>
              )}
              <label
                className={
                  noticeAcknowledged
                    ? "flex items-start gap-2.5 rounded-lg border border-success/30 bg-success/5 p-3.5 text-sm text-foreground"
                    : "flex items-start gap-2.5 rounded-lg border border-border bg-background/70 p-3.5 text-sm text-foreground transition-colors hover:border-primary/30"
                }
              >
                <Checkbox
                  checked={noticeAcknowledged}
                  disabled={noticeDisabled}
                  onChange={async (event) => {
                    if (!event.target.checked) return;
                    setNoticeAckError(null);
                    try {
                      await monitoringApi.acknowledgeNotice(
                        sessionId,
                        "1"
                      );
                      setNoticeAckOverride(true);
                      void queryClient.invalidateQueries({
                        queryKey: ["student", "monitoring-notice", sessionId],
                      });
                      void queryClient.invalidateQueries({
                        queryKey:
                          studentExamSessionsQueryKeys.context(sessionId),
                      });
                    } catch (error) {
                      setNoticeAckError(getApiErrorMessage(error));
                      setNoticeAckOverride(false);
                      void queryClient.invalidateQueries({
                        queryKey:
                          studentExamSessionsQueryKeys.context(sessionId),
                      });
                    }
                  }}
                  className="mt-1"
                />
                <span>
                  <span className="block font-medium text-foreground">
                    {noticeAcknowledged
                      ? "Notice acknowledged"
                      : "I acknowledge this monitoring notice."}
                  </span>
                  <span className="mt-0.5 block text-xs leading-5 text-secondary">
                    This is not browser camera permission and is not legal
                    consent.
                  </span>
                </span>
              </label>
            </div>
          </section>
        )}

        <section
          aria-labelledby="participation-title"
          className={`${studentSurfaceClass} ${
            !terminal && noticeAcknowledged && joinStatus === "invited"
              ? "border-primary/50 ring-2 ring-primary/15"
              : joinStatus === "joined" || joinStatus === "submitted"
                ? "border-success/30"
                : ""
          }`}
        >
          <div className="border-b border-border px-5 py-4 sm:px-6">
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`rounded-md px-2 py-0.5 text-[11px] font-semibold ${
                  joinStatus === "joined" || joinStatus === "submitted"
                    ? "bg-success/15 text-success-strong"
                    : "bg-primary-soft text-primary"
                }`}
              >
                {joinStatus === "joined" || joinStatus === "submitted"
                  ? "Step 2 ✓"
                  : "Step 2"}
              </span>
              <h2
                id="participation-title"
                className="text-section-title text-foreground"
              >
                Participation
              </h2>
            </div>
            <p className="mt-0.5 text-description text-secondary">
              {terminal
                ? "Your participation record for this session."
                : "Join the session, then submit when you finish."}
            </p>
          </div>
          <div className="space-y-4 p-5 sm:p-6">
            {participationLoading && joinStatus === "invited" && !context ? (
              <p className="text-sm leading-6 text-secondary">
                Loading join status…
              </p>
            ) : (
              <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5">
                <span className="text-sm text-secondary">Join status</span>
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge tone={participantStatusTone(joinStatus)}>
                    {participantStatusLabel(joinStatus)}
                  </StatusBadge>
                  {joinStatus === "joined" && joinedAt && (
                    <span className="text-xs text-secondary">
                      Joined {formatDateTime(joinedAt)}
                    </span>
                  )}
                  {joinStatus === "submitted" && submittedAt && (
                    <span className="text-xs text-secondary">
                      Submitted {formatDateTime(submittedAt)}
                    </span>
                  )}
                </div>
              </div>
            )}

            {joinError && (
              <AlertMessage tone="danger" role="alert">
                {joinError}
              </AlertMessage>
            )}

            {!terminal && (
              <div className="flex flex-wrap items-center gap-2">
                {canJoin && context?.session.requires_join_code && (
                  <input
                    type="text"
                    value={joinCode}
                    onChange={(e) => setJoinCode(e.target.value)}
                    placeholder="Enter join code"
                    aria-label="Exam join code"
                    className="h-9 rounded-md border border-border bg-background px-3 text-sm text-foreground placeholder:text-secondary focus:border-primary focus:outline-none"
                  />
                )}
                {canJoin && (
                  <Button
                    onClick={() => joinMutation.mutate()}
                    disabled={
                      busy ||
                      (Boolean(context?.session.requires_join_code) &&
                        joinCode.trim().length === 0)
                    }
                  >
                    {joinMutation.isPending ? "Joining…" : "Join exam session"}
                  </Button>
                )}
                {attemptLink && (
                  <Button
                    asChild
                    variant={attemptLink.primary ? "primary" : "secondary"}
                  >
                    <Link
                      href={attemptHref}
                      aria-label={attemptLink.label}
                      onClick={markAttemptAutoStart}
                    >
                      {attemptLink.label}
                      <ArrowRight className="ml-2 h-4 w-4" aria-hidden="true" />
                    </Link>
                  </Button>
                )}
                {showSubmitButton && (
                  <Button
                    variant={
                      joinStatus === "submitted" ? "secondary" : "primary"
                    }
                    onClick={() => submitMutation.mutate()}
                    disabled={submitDisabled}
                  >
                    {joinStatus === "submitted"
                      ? "Submitted"
                      : submitMutation.isPending
                        ? "Submitting…"
                        : "Submit exam session"}
                  </Button>
                )}
              </div>
            )}

            {terminal && attemptLink && (
              <Button
                asChild
                variant={attemptLink.primary ? "primary" : "secondary"}
              >
                <Link href={attemptHref} aria-label={attemptLink.label}>
                  {attemptLink.label}
                </Link>
              </Button>
            )}

            {joinStatus === "submitted" && (
              <>
                <AlertMessage tone="success" title="Session submitted">
                  {submittedAt
                    ? `Submitted on ${formatDateTime(submittedAt)}. Your saved record is in History.`
                    : "Your session is submitted. Your saved record is in History."}
                </AlertMessage>
                <Button
                  asChild
                  variant="secondary"
                  size="sm"
                >
                  <Link href="/student/history">Open history</Link>
                </Button>
              </>
            )}

            {!terminal && session.status === "scheduled" && (
              <p className="text-xs leading-5 text-secondary">
                This session has not started yet. Join when an administrator
                starts it.
              </p>
            )}
            {!terminal &&
              session.status === "running" &&
              joinStatus === "invited" && (
                <p className="text-xs leading-5 text-secondary">
                  Join the session before you start monitoring.
                </p>
              )}
            {!terminal &&
              session.status === "running" &&
              joinStatus === "joined" && (
                <p className="text-xs leading-5 text-secondary">
                  You have joined. Start camera monitoring when you are ready.
                </p>
              )}
            {!terminal &&
              !context &&
              !participant &&
              !participationLoading && (
                <p className="text-xs leading-5 text-secondary">
                  Use the join action first. After you join, the submit action
                  appears in this card.
                </p>
              )}
          </div>
        </section>

        {!terminal && (
          <section
            aria-labelledby="camera-title"
            className={`${studentSurfaceClass} ${
              noticeAcknowledged &&
              joinStatus === "joined" &&
              !monitoringActive
                ? "border-primary/50 ring-2 ring-primary/15"
                : monitoringActive
                  ? "border-success/30"
                  : ""
            }`}
          >
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border px-5 py-4 sm:px-6">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded-md bg-primary-soft px-2 py-0.5 text-[11px] font-semibold text-primary">
                    Step 3
                  </span>
                  <h2
                    id="camera-title"
                    className="text-section-title text-foreground"
                  >
                    Camera and monitoring
                  </h2>
                </div>
                <p className="mt-0.5 text-description text-secondary">
                  Start monitoring to turn on your camera. Checks run
                  automatically while you take the exam.
                </p>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="shrink-0"
                onClick={() => {
                  if (sharedMonitoring) {
                    sharedMonitoring.setVoiceAlerts((prev) => !prev);
                  } else {
                    setVoiceAlerts((prev) => {
                      const next = !prev;
                      voiceAlertsRef.current = next;
                      return next;
                    });
                  }
                }}
                aria-pressed={effectiveVoiceAlerts}
                title={
                  effectiveVoiceAlerts
                    ? "Mute voice alerts"
                    : "Enable voice alerts"
                }
              >
                {effectiveVoiceAlerts ? (
                  <Volume2 className="mr-1.5 h-4 w-4" aria-hidden="true" />
                ) : (
                  <VolumeX className="mr-1.5 h-4 w-4" aria-hidden="true" />
                )}
                {effectiveVoiceAlerts ? "Voice on" : "Muted"}
              </Button>
            </div>
            <div className="space-y-4 p-5 sm:p-6">
              <StudentMonitoringStatusPanel
                monitoring={monitoring}
                cameraStatus={effectiveCameraStatus as StudentCameraStatus}
                cameraError={effectiveCameraError}
                monitoringActive={monitoringActive}
                serviceAvailable={monitoringServiceAvailable}
                calibrationProgress={
                  monitoringActive ? calibrationProgress : null
                }
              />

              {monitoringError && (
                <AlertMessage tone="danger" role="alert">
                  {monitoringError}
                </AlertMessage>
              )}

              {effectiveCameraError && (
                <AlertMessage tone="danger" role="alert">
                  {effectiveCameraError}
                </AlertMessage>
              )}

              {(effectiveCameraStatus === "disconnected" ||
                effectiveCameraStatus === "error") && (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => void effectiveStartCamera()}
                >
                  Restart camera
                </Button>
              )}

              {!terminal && joinStatus !== "submitted" ? (
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    onClick={() => startMonitoringMutation.mutate()}
                    disabled={startDisabled}
                  >
                    <Play className="mr-2 h-4 w-4" aria-hidden="true" />
                    {startMonitoringMutation.isPending
                      ? "Starting…"
                      : monitoringActive
                        ? "Refresh monitoring"
                        : retryMonitoring
                          ? "Retry monitoring"
                          : "Start monitoring"}
                  </Button>
                  {monitoring &&
                    monitoring.status !== "ended" &&
                    monitoring.status !== "failed" && (
                      <Button
                        variant="secondary"
                        onClick={() => setConfirmStop(true)}
                        disabled={busy}
                      >
                        <Square className="mr-2 h-4 w-4" aria-hidden="true" />
                        Stop monitoring
                      </Button>
                    )}
                </div>
              ) : (
                <p className="text-xs leading-5 text-secondary">
                  {terminal
                    ? "This session has ended. Monitoring controls are closed."
                    : "Monitoring has ended for this session."}
                </p>
              )}

              {!terminal && !noticeAcknowledged && !noticeLoading && (
                <p className="text-xs leading-5 text-secondary">
                  Acknowledge the monitoring notice to start monitoring.
                </p>
              )}

              {!terminal &&
                noticeAcknowledged &&
                session.status !== "running" && (
                  <p className="text-xs leading-5 text-secondary">
                    Monitoring starts only after an administrator starts the
                    exam session.
                  </p>
                )}

              {!terminal &&
                session.status === "running" &&
                noticeAcknowledged &&
                context &&
                joinStatus === "invited" && (
                  <p className="text-xs leading-5 text-secondary">
                    Join the session before you start monitoring.
                  </p>
                )}

              {!terminal &&
                session.status === "running" &&
                noticeAcknowledged &&
                context &&
                joinStatus !== "invited" &&
                !canStartMonitoring &&
                !monitoringActive &&
                monitoring?.status !== "ended" && (
                  <p className="text-xs leading-5 text-secondary">
                    Monitoring is not available for this session right now.
                    Check the session status or try again.
                  </p>
                )}

              {!terminal &&
                joinStatus !== "submitted" &&
                monitoring?.status === "ended" && (
                  <p className="text-xs leading-5 text-secondary">
                    Monitoring has ended for this session. Submit your session
                    when you finish.
                  </p>
                )}

              {effectiveNetworkStatus === "reconnecting" && (
                <p role="status" className="text-xs font-medium text-warning">
                  Connection problem. Reconnecting…
                </p>
              )}
              {effectiveNetworkStatus === "unavailable" && (
                <p role="status" className="text-xs font-medium text-danger">
                  Connection problem. Trying again in a few seconds.
                </p>
              )}
              {effectiveNetworkStatus === "recovered" && (
                <p role="status" className="text-xs font-medium text-success">
                  Connection restored. Monitoring continues.
                </p>
              )}

              <div
                className={
                  effectiveCapturing
                    ? "relative mx-auto w-full max-w-lg overflow-hidden rounded-xl border border-border bg-sidebar"
                    : "relative mx-auto w-full max-w-lg overflow-hidden rounded-xl border border-border bg-surface"
                }
              >
                <video
                  ref={videoRef}
                  autoPlay
                  playsInline
                  muted
                  className={
                    effectiveCapturing
                      ? "aspect-video w-full bg-sidebar object-cover"
                      : "hidden"
                  }
                />
                <canvas ref={canvasRef} className="hidden" />
                <canvas
                  ref={overlayCanvasRef}
                  aria-hidden="true"
                  className={
                    effectiveCapturing
                      ? "pointer-events-none absolute inset-0 h-full w-full object-cover"
                      : "hidden"
                  }
                />
                {effectiveCapturing &&
                  (() => {
                    const activeAlerts =
                      Array.isArray(effectiveLastObservations?.active_states) &&
                      (effectiveLastObservations.active_states as string[]).length > 0
                        ? (effectiveLastObservations.active_states as string[])
                        : Array.isArray(effectiveLastObservations?.recorded_events)
                          ? (effectiveLastObservations.recorded_events as string[])
                          : [];
                    const hasAlert = activeAlerts.length > 0;
                    return (
                      <div className="pointer-events-none absolute left-3 top-3 flex items-center gap-2 rounded-full bg-sidebar/85 px-3 py-1 text-xs font-medium text-white shadow-subtle">
                        <span
                          className={
                            hasAlert
                              ? "h-2 w-2 animate-pulse rounded-full bg-danger"
                              : monitoring?.calibration_status === "calibrated"
                                ? "h-2 w-2 rounded-full bg-success"
                                : "h-2 w-2 animate-pulse rounded-full bg-warning"
                          }
                          aria-hidden="true"
                        />
                        <span>
                          {hasAlert
                            ? activeAlerts
                                .map((e) => eventTypeLabel(e))
                                .join(" · ")
                            : monitoring?.calibration_status === "calibrated"
                              ? "Monitoring active"
                              : "Camera check in progress"}
                        </span>
                      </div>
                    );
                  })()}
                {!effectiveCapturing && (
                  <div className="flex aspect-video w-full flex-col items-center justify-center gap-2.5 bg-background/70 px-5 text-center">
                    <span
                      aria-hidden="true"
                      className="flex h-11 w-11 items-center justify-center rounded-full bg-surface text-secondary ring-1 ring-inset ring-border/70"
                    >
                      <CameraOff className="h-5 w-5" />
                    </span>
                    <p className="text-sm font-medium text-foreground">
                      Camera preview is off
                    </p>
                    <p className="max-w-xs text-xs leading-5 text-secondary">
                      The preview appears here after monitoring starts and the
                      monitoring service is active.
                    </p>
                  </div>
                )}
              </div>

              {effectiveCapturing && (
                <p className="text-xs text-secondary" role="status">
                  Camera preview is active.{" "}
                  {monitoring?.calibration_status === "calibrated"
                    ? "Checks run every second."
                    : "Camera check in progress. Please look straight at the screen."}
                </p>
              )}

              {monitoringActive && monitoring && (
                <div className="space-y-2 rounded-lg bg-background/60 px-4 py-3 text-xs text-secondary">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="font-medium text-foreground">
                      Screen and microphone
                    </p>
                    {effectiveScreenStatus === "recording" ? (
                      <StatusBadge tone="success">
                        Screen recording on
                      </StatusBadge>
                    ) : (
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        onClick={() => void effectiveStartScreenRecording()}
                      >
                        Start screen recording
                      </Button>
                    )}
                  </div>
                  <p>Screen: {screenStatusMessage(effectiveScreenStatus)}</p>
                  {effectiveScreenSurfaceError && (
                    <AlertMessage tone="warning" role="alert">
                      {effectiveScreenSurfaceError}
                    </AlertMessage>
                  )}
                  <p>Microphone: {audioStatusMessage(effectiveAudioStatus)}</p>
                </div>
              )}

              {effectiveLastObservations && monitoringActive && (
                <div className="space-y-2 rounded-lg bg-background/60 px-4 py-3 text-xs text-secondary">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="font-medium text-foreground">Live checks</p>
                    <span>
                      People in frame:{" "}
                      {String(effectiveLastObservations.face_count ?? "unknown")}
                    </span>
                  </div>
                  {effectiveRecentDetections.length > 0 && (
                    <ul className="space-y-2 border-t border-border/70 pt-2">
                      {effectiveRecentDetections.map((entry) => (
                        <li
                          key={entry.id}
                          className="flex items-center justify-between gap-3 text-danger"
                        >
                          <div className="flex min-w-0 items-center gap-2.5">
                            {entry.snapshot && (
                              // eslint-disable-next-line @next/next/no-img-element
                              <img
                                src={entry.snapshot}
                                alt="Snapshot of a recorded check event"
                                className="h-9 w-12 shrink-0 rounded border border-border object-cover"
                              />
                            )}
                            <span className="truncate font-medium">
                              {entry.events
                                .map((e) => eventTypeLabel(e))
                                .join(", ")}
                            </span>
                          </div>
                          <span className="shrink-0 text-[11px] text-secondary">
                            {entry.time}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}

              <p className="text-xs leading-5 text-secondary">
                Your camera preview stays on this page. Automated checks are
                reviewed by a supervisor.
              </p>
            </div>
          </section>
        )}

        {!terminal && monitoring?.id && (
          <SessionChatPanel
            channel={`monitoring:${monitoring.id}`}
            title="Supervisor chat"
            subtitle="Message your supervisor privately if you need help during the exam."
          />
        )}

        <section
          aria-labelledby="exam-info-title"
          className={studentSurfaceClass}
        >
          <div className="border-b border-border px-5 py-4 sm:px-6">
            <h2
              id="exam-info-title"
              className="text-section-title text-foreground"
            >
              Exam information
            </h2>
            <p className="mt-0.5 text-description text-secondary">
              Instructions and timing for this exam.
            </p>
          </div>
          <div className="space-y-4 p-5 sm:p-6">
            {durationMinutes > 0 && (
              <p className="text-sm text-secondary">
                Duration:{" "}
                <span className="font-medium text-foreground">
                  {durationMinutes} minutes
                </span>
              </p>
            )}
            {instructions ? (
              <div>
                <h3 className="text-sm font-medium text-foreground">
                  Instructions
                </h3>
                <p className="mt-1.5 whitespace-pre-line text-sm leading-6 text-secondary">
                  {instructions}
                </p>
              </div>
            ) : (
              <p className="text-sm leading-6 text-secondary">
                No extra instructions were provided for this exam.
              </p>
            )}
          </div>
        </section>

        <details className={studentSurfaceClass}>
          <summary className="cursor-pointer select-none px-5 py-4 hover:bg-accent/40 sm:px-6">
            <h2
              id="session-details-title"
              className="inline text-sm font-semibold text-foreground"
            >
              Session details
            </h2>
          </summary>
          <div className="border-t border-border p-5 sm:p-6">
            <DetailList>
              <DetailItem label="Scheduled start">
                {formatDateTime(session.scheduled_start)}
              </DetailItem>
              <DetailItem label="Scheduled end">
                {formatDateTime(session.scheduled_end)}
              </DetailItem>
              <DetailItem label="Started at">
                {session.started_at
                  ? formatDateTime(session.started_at)
                  : "Not started"}
              </DetailItem>
              <DetailItem label="Ended at">
                {session.ended_at
                  ? formatDateTime(session.ended_at)
                  : "Not ended"}
              </DetailItem>
            </DetailList>
          </div>
        </details>
      </div>

      <ConfirmDialog
        open={confirmStop}
        onOpenChange={(open) => {
          if (!open) setConfirmStop(false);
        }}
        title="Stop monitoring"
        description="Stop the monitoring session and camera capture for this exam session? You can start it again if the worker is available."
        confirmLabel="Stop monitoring"
        destructive
        loading={stopMonitoringMutation.isPending}
        onConfirm={() => stopMonitoringMutation.mutate()}
      />
    </div>
  );
}

export { StudentSessionDetail as StudentExamDetail };
export { StudentSessionDetail as StudentExamSessionDetail };
