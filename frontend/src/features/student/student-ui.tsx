"use client";

import Link from "next/link";
import {
  CalendarDays,
  Check,
  CheckCircle2,
  ChevronRight,
  Clock3,
} from "lucide-react";
import type {
  ExamSession,
  ExamSessionStatus,
  StudentMonitoringSession,
} from "@/types";
import { StatusBadge } from "@/components/ui/status-badge";
import { Button } from "@/components/ui/button";
import { getStatusPresentation, statusTone, type StatusTone } from "@/lib/status";
import { formatDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import {
  examSessionStatusLabel,
  examSessionStatusTone,
} from "@/features/exam-sessions/constants";

/** Shared flat surface used by student sections. Subtle border, soft shadow. */
export const studentSurfaceClass =
  "min-w-0 overflow-hidden rounded-xl border border-border bg-surface shadow-subtle transition-shadow duration-200 hover:shadow-card";

const SESSION_PRIORITY: Record<ExamSessionStatus, number> = {
  running: 0,
  scheduled: 1,
  finished: 2,
  cancelled: 3,
};

/** Running first, then upcoming, then recent finished and cancelled sessions. */
export function sortStudentSessions(sessions: ExamSession[]) {
  return [...sessions].sort((a, b) => {
    const priority =
      SESSION_PRIORITY[a.status] - SESSION_PRIORITY[b.status];
    if (priority !== 0) return priority;
    if (a.status === "finished" || a.status === "cancelled") {
      return b.scheduled_start.localeCompare(a.scheduled_start);
    }
    return a.scheduled_start.localeCompare(b.scheduled_start);
  });
}

const monthFormatter = new Intl.DateTimeFormat(undefined, { month: "short" });
const weekdayFormatter = new Intl.DateTimeFormat(undefined, {
  weekday: "short",
});
const scheduleDayFormatter = new Intl.DateTimeFormat(undefined, {
  weekday: "short",
  month: "short",
  day: "numeric",
  year: "numeric",
});
const scheduleTimeFormatter = new Intl.DateTimeFormat(undefined, {
  hour: "numeric",
  minute: "2-digit",
});

/**
 * One readable schedule range shared by every student page.
 * Same-day sessions show the date once: "Mon, Dec 28, 2026 · 9:00 AM – 10:00 AM".
 */
export function formatScheduleRange(
  startValue: string | null | undefined,
  endValue: string | null | undefined
): string {
  if (!startValue) return "Schedule not set";
  const start = new Date(startValue);
  if (Number.isNaN(start.getTime())) return "Schedule not set";
  const end = endValue ? new Date(endValue) : null;
  const validEnd = end && !Number.isNaN(end.getTime()) ? end : null;
  const startTime = scheduleTimeFormatter.format(start);
  if (!validEnd) return `${scheduleDayFormatter.format(start)} · ${startTime}`;
  const sameDay =
    start.getFullYear() === validEnd.getFullYear() &&
    start.getMonth() === validEnd.getMonth() &&
    start.getDate() === validEnd.getDate();
  if (sameDay) {
    return `${scheduleDayFormatter.format(start)} · ${startTime} – ${scheduleTimeFormatter.format(validEnd)}`;
  }
  return `${scheduleDayFormatter.format(start)} ${startTime} – ${scheduleDayFormatter.format(validEnd)} ${scheduleTimeFormatter.format(validEnd)}`;
}

interface SessionDateTileProps {
  value: string;
  /** Draws attention to the session that needs action next. */
  emphasis?: boolean;
  className?: string;
}

/** Calendar-style date tile shared by every student session list. */
export function SessionDateTile({
  value,
  emphasis = false,
  className,
}: SessionDateTileProps) {
  const date = new Date(value);
  const valid = !Number.isNaN(date.getTime());
  return (
    <div
      aria-hidden="true"
      className={cn(
        "flex h-[52px] w-[52px] shrink-0 flex-col items-center justify-center rounded-lg text-center leading-none",
        emphasis
          ? "bg-primary text-white shadow-subtle"
          : "bg-background text-foreground ring-1 ring-inset ring-border/70",
        className
      )}
    >
      <span className="text-[10px] font-semibold uppercase tracking-[0.08em]">
        {valid ? monthFormatter.format(date) : "—"}
      </span>
      <span
        className={cn(
          "my-0.5 text-[18px] font-semibold tabular-nums",
          emphasis ? "text-white" : "text-foreground"
        )}
      >
        {valid ? date.getDate() : "—"}
      </span>
      <span className="text-[10px] font-medium uppercase tracking-[0.08em]">
        {valid ? weekdayFormatter.format(date) : ""}
      </span>
    </div>
  );
}

/** Plain-language monitoring status for students. */
export function studentMonitoringLabel(status: string) {
  switch (status) {
    case "pending":
      return "Not started";
    case "connecting":
      return "Starting";
    case "calibrating":
      return "Camera check";
    case "monitoring":
      return "Monitoring on";
    case "disconnected":
      return "Disconnected";
    case "failed":
      return "Needs attention";
    case "ended":
      return "Ended";
    default:
      return getStatusPresentation("monitoring", status).label;
  }
}

export function studentMonitoringTone(status: string): StatusTone {
  return statusTone("monitoring", status);
}

/** Plain-language camera check status for students. */
export function studentCameraCheckLabel(status: string) {
  switch (status) {
    case "not_started":
      return "Not started";
    case "collecting":
      return "Checking…";
    case "calibrated":
      return "Ready";
    case "failed":
      return "Needs attention";
    default:
      return getStatusPresentation("calibration", status).label;
  }
}

export function studentCameraCheckTone(status: string): StatusTone {
  return statusTone("calibration", status);
}

function formatDuration(ms: number) {
  if (ms < 60000) return "under a minute";
  const minutes = Math.round(ms / 60000);
  if (minutes < 60) return `${minutes} minute${minutes === 1 ? "" : "s"}`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} hour${hours === 1 ? "" : "s"}`;
  const days = Math.round(hours / 24);
  return `${days} day${days === 1 ? "" : "s"}`;
}

/**
 * Short timing hint such as "Starts in 2 hours" or "Ends in 30 minutes".
 * Returns null when the timestamps are missing or not useful.
 */
export function relativeSessionTiming(
  session: Pick<ExamSession, "status" | "scheduled_start" | "scheduled_end">,
  now: number = Date.now()
): string | null {
  const start = new Date(session.scheduled_start).getTime();
  const end = new Date(session.scheduled_end).getTime();
  if (Number.isNaN(start) || Number.isNaN(end)) return null;

  if (session.status === "scheduled") {
    if (start > now) return `Starts in ${formatDuration(start - now)}`;
    return "Waiting to start";
  }
  if (session.status === "running") {
    if (end > now) return `Ends in ${formatDuration(end - now)}`;
    return "Running now";
  }
  if (session.status === "cancelled") return "Cancelled";
  return null;
}

/** Plain exam-session status badge used on every student page. */
export function SessionStatusBadge({
  status,
  dot = true,
  className,
}: {
  status: ExamSession["status"];
  dot?: boolean;
  className?: string;
}) {
  return (
    <StatusBadge
      tone={examSessionStatusTone(status)}
      dot={dot}
      className={className}
    >
      {examSessionStatusLabel(status)}
    </StatusBadge>
  );
}

function completionLine(
  session: ExamSession,
  submittedAt?: string | null
): string | null {
  if (submittedAt) return `Submitted ${formatDateTime(submittedAt)}`;
  if (session.status === "finished" && session.ended_at) {
    return `Ended ${formatDateTime(session.ended_at)}`;
  }
  if (session.status === "cancelled") {
    return session.ended_at
      ? `Cancelled ${formatDateTime(session.ended_at)}`
      : "Cancelled";
  }
  return null;
}

interface StudentSessionRowProps {
  session: ExamSession;
  examTitle?: string | null;
  /** Show the relative timing hint (dashboard and My exams). */
  showTiming?: boolean;
  /** Submission timestamp from participation data (history). */
  submittedAt?: string | null;
  className?: string;
}

/**
 * Shared session row for the dashboard, My exams, and history pages.
 * The exam title is primary. The schedule is shown in one consistent format.
 */
export function StudentSessionRow({
  session,
  examTitle,
  showTiming = true,
  submittedAt,
  className,
}: StudentSessionRowProps) {
  const running = session.status === "running";
  const timing = showTiming ? relativeSessionTiming(session) : null;
  const title = examTitle?.trim() || "Exam session";
  const ctaLabel = running ? "Open session" : "View session";
  const completion = completionLine(session, submittedAt);

  return (
    <li
      className={cn(
        "relative flex flex-col gap-4 px-5 py-5 transition-colors sm:flex-row sm:items-center sm:justify-between sm:gap-6 sm:px-6",
        running ? "bg-primary-soft/30" : "hover:bg-background/60",
        className
      )}
    >
      {running && (
        <span
          aria-hidden="true"
          className="absolute inset-y-3 left-0 w-[3px] rounded-r-full bg-primary"
        />
      )}
      <div className="flex min-w-0 flex-1 items-start gap-4">
        <SessionDateTile
          value={session.scheduled_start}
          emphasis={running}
        />
        <div className="min-w-0 flex-1 space-y-1.5">
          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
            <h3 className="break-words text-[15px] font-semibold leading-5 tracking-[-0.01em] text-foreground">
              {title}
            </h3>
            <SessionStatusBadge status={session.status} />
          </div>
          <p className="flex flex-wrap items-start gap-x-1.5 gap-y-0.5 text-[13px] leading-5 text-secondary">
            <CalendarDays
              className="mt-0.5 h-3.5 w-3.5 shrink-0"
              aria-hidden="true"
            />
            <span className="min-w-0">
              {formatScheduleRange(
                session.scheduled_start,
                session.scheduled_end
              )}
            </span>
          </p>
          {timing && !completion && (
            <p className="flex items-center gap-1.5 text-xs font-medium text-primary">
              <Clock3 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              {timing}
            </p>
          )}
          {completion && (
            <p className="flex items-center gap-1.5 text-xs text-secondary">
              <CheckCircle2
                className={cn(
                  "h-3.5 w-3.5 shrink-0",
                  session.status === "cancelled"
                    ? "text-secondary"
                    : "text-success"
                )}
                aria-hidden="true"
              />
              <span>{completion}</span>
            </p>
          )}
        </div>
      </div>
      <Button
        asChild
        variant={running ? "primary" : "secondary"}
        size="md"
        className="w-full shrink-0 sm:w-auto"
      >
        <Link
          href={`/student/exams/${session.id}`}
          aria-label={`${ctaLabel} for ${title}`}
        >
          {ctaLabel}
          <ChevronRight className="ml-1 h-4 w-4" aria-hidden="true" />
        </Link>
      </Button>
    </li>
  );
}

export interface WorkflowStep {
  label: string;
  caption: string;
  done: boolean;
}

/** Step tracker for the real backend workflow on the session page. */
export function WorkflowProgress({
  steps,
  ariaLabel = "Exam session steps",
  className,
}: {
  steps: WorkflowStep[];
  ariaLabel?: string;
  className?: string;
}) {
  const currentIndex = steps.findIndex((step) => !step.done);
  return (
    <ol
      aria-label={ariaLabel}
      className={cn(
        "grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-border bg-border/60 lg:grid-cols-4",
        className
      )}
    >
      {steps.map((item, index) => {
        const isCurrent = index === currentIndex;
        return (
          <li
            key={item.label}
            aria-current={isCurrent ? "step" : undefined}
            className={cn(
              "flex items-start gap-2.5 bg-surface px-3.5 py-3.5 sm:px-4",
              isCurrent && "bg-primary-soft ring-1 ring-inset ring-primary/20"
            )}
          >
            <span
              aria-hidden="true"
              className={cn(
                "mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold",
                item.done
                  ? "bg-primary text-white shadow-sm"
                  : isCurrent
                    ? "border-2 border-primary bg-surface text-primary ring-4 ring-primary/15"
                    : "border border-border bg-background text-secondary"
              )}
            >
              {item.done ? <Check className="h-3 w-3" /> : index + 1}
            </span>
            <span className="min-w-0">
              <span
                className={cn(
                  "block text-[13px] leading-5",
                  item.done || isCurrent
                    ? "font-semibold text-foreground"
                    : "font-medium text-secondary"
                )}
              >
                {isCurrent && <span className="sr-only">Current step: </span>}
                {item.label}
              </span>
              <span className="mt-0.5 block text-[11px] leading-4 text-secondary">
                {item.done ? "Completed" : item.caption}
              </span>
            </span>
          </li>
        );
      })}
    </ol>
  );
}

export type StudentCameraStatus =
  | "idle"
  | "starting"
  | "ready"
  | "disconnected"
  | "error";

function cameraAvailability(status: StudentCameraStatus): {
  label: string;
  tone: StatusTone;
} {
  switch (status) {
    case "starting":
      return { label: "Starting…", tone: "info" };
    case "ready":
      return { label: "On", tone: "success" };
    case "disconnected":
      return { label: "Disconnected", tone: "warning" };
    case "error":
      return { label: "Unavailable", tone: "danger" };
    default:
      return { label: "Off", tone: "neutral" };
  }
}

function cameraPermission(
  status: StudentCameraStatus,
  error?: string | null
): { label: string; tone: StatusTone } {
  if (status === "ready" || status === "starting") {
    return { label: "Allowed", tone: "success" };
  }
  if (status === "disconnected") {
    return { label: "Allowed", tone: "neutral" };
  }
  if (status === "error") {
    if (error && /permission|denied|notallowed/i.test(error)) {
      return { label: "Blocked", tone: "danger" };
    }
    if (error && /not supported|unsupported/i.test(error)) {
      return { label: "Not supported", tone: "danger" };
    }
    if (error && /not found|no camera|devicesnotfound/i.test(error)) {
      return { label: "No camera found", tone: "danger" };
    }
    return { label: "Needs attention", tone: "danger" };
  }
  return { label: "Not requested yet", tone: "neutral" };
}

function StatusRow({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="min-w-0">
      <dt className="text-xs font-medium text-secondary">{label}</dt>
      <dd className="mt-1 text-sm text-foreground">{children}</dd>
    </div>
  );
}

export interface StudentMonitoringStatusPanelProps {
  monitoring: StudentMonitoringSession | null;
  cameraStatus: StudentCameraStatus;
  cameraError?: string | null;
  monitoringActive: boolean;
  /** null means the service has not been checked yet. */
  serviceAvailable?: boolean | null;
  calibrationProgress?: {
    samples: number;
    required: number;
    calibrated: boolean;
  } | null;
}

/**
 * Separate camera, permission, monitoring lifecycle, and camera-check states
 * in plain student language.
 */
export function StudentMonitoringStatusPanel({
  monitoring,
  cameraStatus,
  cameraError,
  monitoringActive,
  serviceAvailable = null,
  calibrationProgress = null,
}: StudentMonitoringStatusPanelProps) {
  const monitoringStatus = monitoring?.status ?? "pending";
  const calibrationStatus =
    calibrationProgress && !calibrationProgress.calibrated
      ? "collecting"
      : (monitoring?.calibration_status ?? "not_started");
  const camera = cameraAvailability(cameraStatus);
  const permission = cameraPermission(cameraStatus, cameraError);
  const stateLabel = monitoringActive
    ? "Active"
    : monitoring
      ? monitoring.status === "ended"
        ? "Finished"
        : "Inactive"
      : "Not started";
  const serviceLabel =
    serviceAvailable === true
      ? "Available"
      : serviceAvailable === false
        ? "Unavailable"
        : "Not checked";
  const serviceTone: StatusTone =
    serviceAvailable === true
      ? "success"
      : serviceAvailable === false
        ? "danger"
        : "neutral";

  return (
    <div className="rounded-lg bg-background px-4 py-4 ring-1 ring-inset ring-border/70">
      <h3 className="text-[13px] font-semibold text-foreground">
        Monitoring details
      </h3>
      <dl className="mt-3 grid gap-x-5 gap-y-3.5 sm:grid-cols-2 lg:grid-cols-3">
        <StatusRow label="Monitoring status">
          <StatusBadge tone={studentMonitoringTone(monitoringStatus)}>
            {studentMonitoringLabel(monitoringStatus)}
          </StatusBadge>
        </StatusRow>
        <StatusRow label="Monitoring state">{stateLabel}</StatusRow>
        <StatusRow label="Camera">
          <StatusBadge tone={camera.tone}>{camera.label}</StatusBadge>
        </StatusRow>
        <StatusRow label="Camera permission">
          <StatusBadge tone={permission.tone}>{permission.label}</StatusBadge>
        </StatusRow>
        <StatusRow label="Camera check">
          <StatusBadge tone={studentCameraCheckTone(calibrationStatus)}>
            {studentCameraCheckLabel(calibrationStatus)}
          </StatusBadge>
        </StatusRow>
        <StatusRow label="Monitoring service">
          <StatusBadge tone={serviceTone}>{serviceLabel}</StatusBadge>
        </StatusRow>
        <StatusRow label="Monitoring started">
          {monitoring?.started_at
            ? formatDateTime(monitoring.started_at)
            : "Not started"}
        </StatusRow>
      </dl>
      {calibrationProgress &&
        !calibrationProgress.calibrated &&
        calibrationProgress.required > 0 && (
          <div className="mt-4 space-y-1.5">
            <p className="text-xs text-secondary">
              Camera check in progress ({calibrationProgress.samples}/
              {calibrationProgress.required}). Look straight at the screen.
            </p>
            <div
              role="progressbar"
              aria-label="Camera check progress"
              aria-valuemin={0}
              aria-valuemax={calibrationProgress.required}
              aria-valuenow={Math.min(
                calibrationProgress.samples,
                calibrationProgress.required
              )}
              className="h-1.5 w-full overflow-hidden rounded-full bg-border/70"
            >
              <div
                className="h-full rounded-full bg-primary transition-all duration-fast"
                style={{
                  width: `${Math.min(
                    100,
                    Math.round(
                      (calibrationProgress.samples /
                        calibrationProgress.required) *
                        100
                    )
                  )}%`,
                }}
              />
            </div>
          </div>
        )}
    </div>
  );
}