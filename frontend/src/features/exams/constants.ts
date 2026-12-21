import {
  EXAM_STATUS_PRESENTATION,
  getStatusPresentation,
  type StatusTone,
} from "@/lib/status";
import type { ExamStatus } from "@/types";

export const EXAM_STATUSES: readonly ExamStatus[] = [
  "draft",
  "published",
  "archived",
];

export const EXAM_STATUS_LABELS: Record<ExamStatus, string> = {
  draft: EXAM_STATUS_PRESENTATION.draft.label,
  published: EXAM_STATUS_PRESENTATION.published.label,
  archived: EXAM_STATUS_PRESENTATION.archived.label,
};

/** Derived from the shared status map. Use `statusTone("exam", status)`. */
export const EXAM_STATUS_BADGE_VARIANT: Record<ExamStatus, StatusTone> = {
  draft: EXAM_STATUS_PRESENTATION.draft.tone,
  published: EXAM_STATUS_PRESENTATION.published.tone,
  archived: EXAM_STATUS_PRESENTATION.archived.tone,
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

export function examStatusLabel(status: ExamStatus | string) {
  return getStatusPresentation("exam", status).label;
}

export function allowedExamStatuses(status: ExamStatus) {
  return EXAM_STATUS_TRANSITIONS[status] ?? [status];
}
