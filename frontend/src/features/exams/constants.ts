import type { BadgeProps } from "@/components/ui/badge";
import type { ExamStatus } from "@/types";

export const EXAM_STATUSES: readonly ExamStatus[] = [
  "draft",
  "published",
  "archived",
];

export const EXAM_STATUS_LABELS: Record<ExamStatus, string> = {
  draft: "Draft",
  published: "Published",
  archived: "Archived",
};

export const EXAM_STATUS_BADGE_VARIANT: Record<
  ExamStatus,
  BadgeProps["variant"]
> = {
  draft: "warning",
  published: "success",
  archived: "default",
};

// Matches backend EXAM_STATUS_TRANSITIONS.
export const EXAM_STATUS_TRANSITIONS: Record<
  ExamStatus,
  readonly ExamStatus[]
> = {
  draft: ["draft", "published", "archived"],
  published: ["published", "archived"],
  archived: ["archived"],
};

export function examStatusLabel(status: ExamStatus) {
  return EXAM_STATUS_LABELS[status] ?? status;
}

export function allowedExamStatuses(status: ExamStatus) {
  return EXAM_STATUS_TRANSITIONS[status] ?? [status];
}
