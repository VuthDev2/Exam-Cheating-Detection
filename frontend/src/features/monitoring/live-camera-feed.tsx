"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { CameraOff } from "lucide-react";
import { monitoringApi } from "@/lib/api";
import { useMonitoringSocket } from "@/hooks/use-monitoring-socket";
import { cn } from "@/lib/utils";

/**
 * Live student camera viewer for administrators and supervisors.
 * Fetches the latest in-memory JPEG frame using authenticated API calls
 * whenever a WebSocket `frame_observed` event arrives or on a 2s fallback.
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
  const objectUrlRef = useRef<string | null>(null);
  const inFlightRef = useRef(false);
  const hasWsStreamRef = useRef(false);

  const revokeCurrent = () => {
    if (objectUrlRef.current) {
      URL.revokeObjectURL(objectUrlRef.current);
      objectUrlRef.current = null;
    }
  };

  const fetchFrame = useCallback(async () => {
    if (!isActive || inFlightRef.current || hasWsStreamRef.current) return;
    inFlightRef.current = true;
    try {
      const blob = await monitoringApi.getLiveFrameBlob(monitoringSessionId);
      if (!blob || blob.size === 0 || hasWsStreamRef.current) return;
      const nextUrl = URL.createObjectURL(blob);
      revokeCurrent();
      objectUrlRef.current = nextUrl;
      setImageUrl(nextUrl);
      setLastUpdated(
        new Date().toLocaleTimeString([], {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
        })
      );
    } catch {
      // Ignore transient frame fetch errors.
    } finally {
      inFlightRef.current = false;
    }
  }, [isActive, monitoringSessionId]);

  useMonitoringSocket(
    isActive ? [`monitoring:${monitoringSessionId}`] : [],
    (msg) => {
      if (msg.type === "live_frame" && typeof msg.frame === "string") {
        hasWsStreamRef.current = true;
        setWsFrameUrl(msg.frame);
        setLastUpdated(
          new Date().toLocaleTimeString([], {
            hour: "2-digit",
            minute: "2-digit",
            second: "2-digit",
          })
        );
        return;
      }
      if (msg.type === "frame_observed" && !hasWsStreamRef.current) {
        void fetchFrame();
      }
    }
  );

  useEffect(() => {
    if (!isActive) {
      hasWsStreamRef.current = false;
      revokeCurrent();
      return;
    }
    const initialTimer = setTimeout(() => {
      void fetchFrame();
    }, 0);
    const timer = setInterval(() => {
      if (!hasWsStreamRef.current) {
        void fetchFrame();
      }
    }, 2000);
    return () => {
      clearTimeout(initialTimer);
      clearInterval(timer);
      revokeCurrent();
    };
  }, [fetchFrame, isActive]);

  const activeSrc = wsFrameUrl ?? imageUrl;

  return (
    <div
      className={cn(
        "relative aspect-video w-full overflow-hidden rounded-lg border border-border bg-sidebar",
        className
      )}
    >
      {activeSrc && isActive ? (
        <>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={activeSrc}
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
