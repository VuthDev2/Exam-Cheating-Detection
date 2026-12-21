import {
  EXAM_SESSION_STATUS_PRESENTATION,
  getStatusPresentation,
  type StatusTone,
} from "@/lib/status";
import type { ExamSessionStatus } from "@/types";

export const EXAM_SESSION_STATUSES: readonly ExamSessionStatus[] = [
  "scheduled",
  "running",
  "finished",
  "cancelled",
];

export const EXAM_SESSION_STATUS_LABELS: Record<
  ExamSessionStatus,
  string
> = {
  scheduled: EXAM_SESSION_STATUS_PRESENTATION.scheduled.label,
  running: EXAM_SESSION_STATUS_PRESENTATION.running.label,
  finished: EXAM_SESSION_STATUS_PRESENTATION.finished.label,
  cancelled: EXAM_SESSION_STATUS_PRESENTATION.cancelled.label,
};

/** Derived from the shared status map. Use `statusTone("examSession", status)`. */
export const EXAM_SESSION_STATUS_BADGE_VARIANT: Record<
  ExamSessionStatus,
  StatusTone
> = {
  scheduled: EXAM_SESSION_STATUS_PRESENTATION.scheduled.tone,
  running: EXAM_SESSION_STATUS_PRESENTATION.running.tone,
  finished: EXAM_SESSION_STATUS_PRESENTATION.finished.tone,
  cancelled: EXAM_SESSION_STATUS_PRESENTATION.cancelled.tone,
};

// Matches backend EXAM_SESSION_STATUS_TRANSITIONS.
export const EXAM_SESSION_STATUS_TRANSITIONS: Record<
  ExamSessionStatus,
  readonly ExamSessionStatus[]
> = {
  scheduled: ["scheduled", "running", "cancelled"],
  running: ["running", "finished", "cancelled"],
  finished: ["finished"],
  cancelled: ["cancelled"],
};

export function examSessionStatusLabel(status: ExamSessionStatus | string) {
  return getStatusPresentation("examSession", status).label;
}

export function examSessionStatusTone(status: ExamSessionStatus | string) {
  return getStatusPresentation("examSession", status).tone;
}

export function canStartSession(status: ExamSessionStatus) {
  return status === "scheduled";
}

export function canFinishSession(status: ExamSessionStatus) {
  return status === "running";
}

export function canCancelSession(status: ExamSessionStatus) {
  return status === "scheduled" || status === "running";
}
