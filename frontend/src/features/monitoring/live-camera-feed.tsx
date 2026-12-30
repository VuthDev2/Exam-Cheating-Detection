"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { CameraOff } from "lucide-react";
import { monitoringApi } from "@/lib/api";
import { useMonitoringSocket } from "@/hooks/use-monitoring-socket";
import {
  createPeerId,
  getIceServers,
  isCandidateInit,
  supportsWebRtc,
} from "@/lib/webrtc";
import { cn } from "@/lib/utils";

const WEBRTC_RETRY_MS = 10_000;

/**
 * Live student camera viewer for administrators and supervisors.
 *
 * Uses a direct WebRTC video stream from the student browser when it connects.
 * Falls back to the latest JPEG frame from the backend: it fetches the frame
 * when a WebSocket `frame_observed` event arrives, or on a 1s poll.
 */
export function LiveCameraFeed({
  monitoringSessionId,
  isActive,
  compact = false,
  className,
}: {
  monitoringSessionId: string;
  isActive: boolean;
  compact?: boolean;
  className?: string;
}) {
  const [imageUrl, setImageUrl] = useState<string | null>(null);
  const [wsFrameUrl, setWsFrameUrl] = useState<string | null>(null);
  const [lastUpdated, setLastUpdated] = useState<string | null>(null);
  const [webrtcActive, setWebrtcActive] = useState(false);
  const objectUrlRef = useRef<string | null>(null);
  const inFlightRef = useRef(false);
  const hasWsStreamRef = useRef(false);
  const webrtcActiveRef = useRef(false);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const peerRef = useRef<RTCPeerConnection | null>(null);
  const pendingIceRef = useRef<RTCIceCandidateInit[]>([]);
  const signalHandlerRef = useRef<
    ((message: Record<string, unknown>) => void) | null
  >(null);

  const channel = `monitoring:${monitoringSessionId}`;

  const revokeCurrent = () => {
    if (objectUrlRef.current) {
      URL.revokeObjectURL(objectUrlRef.current);
      objectUrlRef.current = null;
    }
  };

  const setUpdatedNow = () => {
    setLastUpdated(
      new Date().toLocaleTimeString([], {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      })
    );
  };

  const fetchFrame = useCallback(async () => {
    if (
      !isActive ||
      inFlightRef.current ||
      hasWsStreamRef.current ||
      webrtcActiveRef.current
    ) {
      return;
    }
    inFlightRef.current = true;
    try {
      const blob = await monitoringApi.getLiveFrameBlob(monitoringSessionId);
      if (!blob || blob.size === 0 || hasWsStreamRef.current) return;
      const nextUrl = URL.createObjectURL(blob);
      revokeCurrent();
      objectUrlRef.current = nextUrl;
      setImageUrl(nextUrl);
      setUpdatedNow();
    } catch {
      // Ignore transient frame fetch errors.
    } finally {
      inFlightRef.current = false;
    }
  }, [isActive, monitoringSessionId]);

  const { sendMessage, connected } = useMonitoringSocket(
    isActive ? [channel] : [],
    (msg) => {
      if (msg.type === "webrtc_signal") {
        signalHandlerRef.current?.(msg);
        return;
      }
      if (msg.type === "live_frame" && typeof msg.frame === "string") {
        hasWsStreamRef.current = true;
        if (webrtcActiveRef.current) return;
        setWsFrameUrl(msg.frame);
        setUpdatedNow();
        return;
      }
      if (msg.type === "frame_observed" && !hasWsStreamRef.current) {
        void fetchFrame();
      }
    }
  );

  // Ask the student browser for a direct WebRTC stream while the session is
  // active and the socket is connected. Retry until a stream arrives.
  useEffect(() => {
    if (!isActive || !connected || !supportsWebRtc()) return;

    const peerId = createPeerId();
    let disposed = false;

    const cleanupPeer = () => {
      pendingIceRef.current = [];
      const pc = peerRef.current;
      if (pc) {
        pc.onicecandidate = null;
        pc.ontrack = null;
        pc.onconnectionstatechange = null;
        try {
          pc.close();
        } catch {
          // Ignore close errors.
        }
        peerRef.current = null;
      }
      webrtcActiveRef.current = false;
      setWebrtcActive(false);
      if (videoRef.current) videoRef.current.srcObject = null;
    };

    const sendSignal = (payload: Record<string, unknown>) => {
      sendMessage({
        action: "webrtc_signal",
        channel,
        peer_id: peerId,
        ...payload,
      });
    };

    const ensurePeer = () => {
      if (peerRef.current) return peerRef.current;
      const pc = new RTCPeerConnection({ iceServers: getIceServers() });
      peerRef.current = pc;
      pc.onicecandidate = (event) => {
        if (event.candidate) {
          sendSignal({ kind: "ice", candidate: event.candidate.toJSON() });
        }
      };
      pc.ontrack = (event) => {
        if (disposed) return;
        const stream = event.streams[0];
        if (stream && videoRef.current) {
          videoRef.current.srcObject = stream;
          void videoRef.current.play().catch(() => {});
        }
        webrtcActiveRef.current = true;
        setWebrtcActive(true);
        setUpdatedNow();
      };
      pc.onconnectionstatechange = () => {
        if (
          pc.connectionState === "failed" ||
          pc.connectionState === "closed"
        ) {
          cleanupPeer();
        }
      };
      return pc;
    };

    const handleSignal = async (raw: Record<string, unknown>) => {
      if (disposed || raw.peer_id !== peerId) return;
      if (raw.kind === "offer" && typeof raw.sdp === "string") {
        // A new offer always starts a new peer connection.
        cleanupPeer();
        const pc = ensurePeer();
        try {
          await pc.setRemoteDescription({ type: "offer", sdp: raw.sdp });
          for (const candidate of pendingIceRef.current.splice(0)) {
            await pc.addIceCandidate(candidate).catch(() => {});
          }
          const answer = await pc.createAnswer();
          await pc.setLocalDescription(answer);
          sendSignal({
            kind: "answer",
            sdp: pc.localDescription?.sdp ?? answer.sdp ?? "",
          });
        } catch {
          cleanupPeer();
        }
      } else if (raw.kind === "ice" && isCandidateInit(raw.candidate)) {
        const pc = peerRef.current;
        if (!pc || !pc.remoteDescription) {
          pendingIceRef.current.push(raw.candidate);
          return;
        }
        await pc.addIceCandidate(raw.candidate).catch(() => {});
      }
    };

    signalHandlerRef.current = (message) => {
      void handleSignal(message);
    };

    const requestStream = () => {
      if (webrtcActiveRef.current) return;
      sendMessage({ action: "webrtc_request", channel, peer_id: peerId });
    };

    requestStream();
    const retryTimer = setInterval(requestStream, WEBRTC_RETRY_MS);
    hasWsStreamRef.current = false;
    revokeCurrent();

    return () => {
      disposed = true;
      clearInterval(retryTimer);
      if (signalHandlerRef.current) signalHandlerRef.current = null;
      cleanupPeer();
    };
  }, [isActive, connected, channel, sendMessage]);

  useEffect(() => {
    if (!isActive) {
      hasWsStreamRef.current = false;
      webrtcActiveRef.current = false;
      revokeCurrent();
      return;
    }
    const initialTimer = setTimeout(() => {
      void fetchFrame();
    }, 0);
    const timer = setInterval(() => {
      if (!hasWsStreamRef.current && !webrtcActiveRef.current) {
        void fetchFrame();
      }
    }, 1000);
    return () => {
      clearTimeout(initialTimer);
      clearInterval(timer);
      revokeCurrent();
    };
  }, [fetchFrame, isActive]);

  const activeSrc = wsFrameUrl ?? imageUrl;
  const showWebrtc = isActive && webrtcActive;
  const showFrame = isActive && !showWebrtc && Boolean(activeSrc);

  return (
    <div
      className={cn(
        "relative aspect-video w-full overflow-hidden rounded-lg border border-border bg-sidebar",
        className
      )}
    >
      <video
        ref={videoRef}
        autoPlay
        playsInline
        muted
        aria-hidden={!showWebrtc}
        className={cn(
          "h-full w-full object-cover",
          showWebrtc ? "block" : "hidden"
        )}
      />

      {showFrame ? (
        <>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={activeSrc ?? undefined}
            alt="Student live camera feed"
            className="h-full w-full object-cover"
          />
          <div className="pointer-events-none absolute left-2.5 top-2.5 flex items-center gap-1.5 rounded-full bg-sidebar/80 px-2.5 py-0.5 text-[11px] font-medium text-white">
            <span
              aria-hidden="true"
              className="h-1.5 w-1.5 animate-pulse rounded-full bg-success"
            />
            Live
            {!compact && lastUpdated ? ` · ${lastUpdated}` : ""}
          </div>
        </>
      ) : showWebrtc ? (
        <div className="pointer-events-none absolute left-2.5 top-2.5 flex items-center gap-1.5 rounded-full bg-sidebar/80 px-2.5 py-0.5 text-[11px] font-medium text-white">
          <span
            aria-hidden="true"
            className="h-1.5 w-1.5 animate-pulse rounded-full bg-success"
          />
          Live
          {!compact && lastUpdated ? ` · ${lastUpdated}` : ""}
        </div>
      ) : (
        <div className="flex h-full w-full flex-col items-center justify-center gap-1.5 bg-background/80 p-3 text-center">
          <CameraOff className="h-5 w-5 text-secondary" aria-hidden="true" />
          <p className="text-xs font-medium text-secondary">
            {isActive
              ? "Waiting for student camera frame…"
              : "Camera feed inactive"}
          </p>
        </div>
      )}
    </div>
  );
}
