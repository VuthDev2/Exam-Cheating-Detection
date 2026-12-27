"use client";

import { useEffect, useRef, useState } from "react";
import {
  Camera,
  CameraOff,
  Megaphone,
  MessageSquare,
  Mic,
  Monitor,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { StatusBadge } from "@/components/ui/status-badge";
import { AlertMessage } from "@/components/feedback/alert-message";
import { useOptionalStudentExamMonitoring } from "./student-monitoring-context";
import { SessionChatPanel } from "@/features/monitoring/session-chat-panel";
import { useMonitoringSocket } from "@/hooks/use-monitoring-socket";

/**
 * Compact live proctoring sidebar rendered during an active exam attempt.
 * Consumes the persistent StudentExamMonitoringProvider from layout.tsx so
 * camera, screen recording, and audio checks stay active across the exam.
 */
export function LiveProctoringDock() {
  const ctx = useOptionalStudentExamMonitoring();
  const previewRef = useRef<HTMLVideoElement | null>(null);
  const [chatOpen, setChatOpen] = useState(false);
  const [announcement, setAnnouncement] = useState<string | null>(null);

  useMonitoringSocket(
    ctx?.sessionId ? [`exam-session:${ctx.sessionId}`] : [],
    (msg) => {
      if (
        msg.type === "chat_message" &&
        msg.channel === `exam-session:${ctx?.sessionId}` &&
        typeof msg.text === "string"
      ) {
        setAnnouncement(msg.text);
      }
    }
  );

  useEffect(() => {
    const el = previewRef.current;
    if (!el) return;
    el.srcObject = ctx?.stream ?? null;
  }, [ctx?.stream]);

  if (!ctx) return null;

  const {
    monitoring,
    capturing,
    screenStatus,
    screenSurfaceError,
    audioStatus,
    calibrationProgress,
    startScreenRecording,
    cameraError,
  } = ctx;

  const isActive =
    monitoring?.status === "connecting" ||
    monitoring?.status === "calibrating" ||
    monitoring?.status === "monitoring";

  if (!isActive && !monitoring) return null;

  const calibrated =
    calibrationProgress?.calibrated === true ||
    monitoring?.calibration_status === "calibrated";

  return (
    <aside
      aria-label="Live proctoring status"
      className="space-y-4 xl:sticky xl:top-24"
    >
      {announcement && (
        <AlertMessage tone="info" role="status" title="Instructor announcement">
          <span className="inline-flex items-start gap-2">
            <Megaphone className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span>{announcement}</span>
          </span>
        </AlertMessage>
      )}
      <div className="overflow-hidden rounded-xl border border-border bg-surface shadow-subtle">
        <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
            <Camera className="h-4 w-4 text-primary" aria-hidden="true" />
            Live proctoring
          </div>
          <StatusBadge tone={isActive ? (calibrated ? "success" : "info") : "neutral"}>
            {isActive
              ? calibrated
                ? "Active"
                : calibrationProgress && calibrationProgress.required > 0
                  ? `Check ${calibrationProgress.samples}/${calibrationProgress.required}`
                  : "Checking"
              : "Inactive"}
          </StatusBadge>
        </div>

        <div className="space-y-3 p-4">
          <div className="relative aspect-video w-full overflow-hidden rounded-lg border border-border bg-sidebar">
            {capturing ? (
              <video
                ref={previewRef}
                autoPlay
                playsInline
                muted
                className="h-full w-full object-cover"
              />
            ) : (
              <div className="flex h-full w-full flex-col items-center justify-center gap-1.5 bg-background/80 p-3 text-center">
                <CameraOff className="h-5 w-5 text-secondary" aria-hidden="true" />
                <p className="text-xs text-secondary">Camera paused</p>
              </div>
            )}
          </div>

          {cameraError && (
            <AlertMessage tone="danger" role="alert">
              {cameraError}
            </AlertMessage>
          )}

          <div className="space-y-2 rounded-lg bg-background/70 p-3 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 text-secondary">
                <Monitor className="h-3.5 w-3.5" aria-hidden="true" />
                Screen share
              </span>
              {screenStatus === "recording" ? (
                <StatusBadge tone="success" dot={false}>
                  Sharing
                </StatusBadge>
              ) : (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => void startScreenRecording()}
                >
                  Share screen
                </Button>
              )}
            </div>
            {screenSurfaceError && (
              <p className="text-[11px] text-warning" role="alert">
                {screenSurfaceError}
              </p>
            )}
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 text-secondary">
                <Mic className="h-3.5 w-3.5" aria-hidden="true" />
                Microphone
              </span>
              <StatusBadge
                tone={audioStatus === "listening" ? "success" : "neutral"}
                dot={false}
              >
                {audioStatus === "listening" ? "Listening" : "Off"}
              </StatusBadge>
            </div>
          </div>

          {monitoring?.id && (
            <Button
              type="button"
              variant={chatOpen ? "primary" : "secondary"}
              size="sm"
              className="w-full"
              onClick={() => setChatOpen((prev) => !prev)}
            >
              <MessageSquare className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
              {chatOpen ? "Hide supervisor chat" : "Message supervisor"}
            </Button>
          )}
        </div>
      </div>

      {chatOpen && monitoring?.id && (
        <SessionChatPanel
          channel={`monitoring:${monitoring.id}`}
          title="Supervisor chat"
          subtitle="Private help & proctor messages."
        />
      )}
    </aside>
  );
}
