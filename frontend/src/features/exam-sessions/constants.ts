import type { BadgeProps } from "@/components/ui/badge";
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
  scheduled: "Scheduled",
  running: "Running",
  finished: "Finished",
  cancelled: "Cancelled",
};

export const EXAM_SESSION_STATUS_BADGE_VARIANT: Record<
  ExamSessionStatus,
  BadgeProps["variant"]
> = {
  scheduled: "primary",
  running: "warning",
  finished: "success",
  cancelled: "danger",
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

export function examSessionStatusLabel(status: ExamSessionStatus) {
  return EXAM_SESSION_STATUS_LABELS[status] ?? status;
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
