import type {
  ExamSessionStatus,
  ExamStatus,
  MonitoringCalibrationStatus,
  MonitoringSessionStatus,
  ParticipantJoinStatus,
  ReviewDecision,
  UserStatus,
} from "@/types";

/**
 * Semantic status tones shared by every badge and status display.
 * Keep category maps separate: unrelated categories must not share values.
 */
export type StatusTone = "neutral" | "info" | "success" | "warning" | "danger";

export interface StatusPresentation {
  /** User-facing label derived from the backend value. */
  label: string;
  tone: StatusTone;
  /** Optional short meaning for detail views and tooltips. */
  description?: string;
}

export type StatusCategory =
  | "user"
  | "exam"
  | "examSession"
  | "participant"
  | "monitoring"
  | "calibration"
  | "review";

export const USER_STATUS_PRESENTATION: Record<UserStatus, StatusPresentation> = {
  active: {
    label: "Active",
    tone: "success",
    description: "The account can sign in with its assigned role.",
  },
  disabled: {
    label: "Disabled",
    tone: "danger",
    description: "The account cannot sign in until it is activated.",
  },
};

export const EXAM_STATUS_PRESENTATION: Record<ExamStatus, StatusPresentation> = {
  draft: {
    label: "Draft",
    tone: "warning",
    description: "The exam is not published for scheduling yet.",
  },
  published: {
    label: "Published",
    tone: "success",
    description: "The exam is available for scheduling.",
  },
  archived: {
    label: "Archived",
    tone: "neutral",
    description: "The exam is retired and stays read-only.",
  },
};

export const EXAM_SESSION_STATUS_PRESENTATION: Record<
  ExamSessionStatus,
  StatusPresentation
> = {
  scheduled: {
    label: "Scheduled",
    tone: "info",
    description: "The session is planned to start at the scheduled time.",
  },
  running: {
    label: "Running",
    tone: "success",
    description: "The session is in progress.",
  },
  finished: {
    label: "Finished",
    tone: "neutral",
    description: "The session ended normally.",
  },
  cancelled: {
    label: "Cancelled",
    tone: "danger",
    description: "The session was cancelled before it finished.",
  },
};

export const PARTICIPANT_STATUS_PRESENTATION: Record<
  ParticipantJoinStatus,
  StatusPresentation
> = {
  invited: {
    label: "Invited",
    tone: "neutral",
    description: "The student is assigned but has not joined yet.",
  },
  joined: {
    label: "Joined",
    tone: "info",
    description: "The student joined the session.",
  },
  submitted: {
    label: "Submitted",
    tone: "success",
    description: "The student submitted work for the session.",
  },
  absent: {
    label: "Absent",
    tone: "danger",
    description: "The student was marked absent.",
  },
};

export const MONITORING_STATUS_PRESENTATION: Record<
  MonitoringSessionStatus,
  StatusPresentation
> = {
  pending: {
    label: "Pending",
    tone: "neutral",
    description: "The monitoring session is created but not connected yet.",
  },
  connecting: {
    label: "Connecting",
    tone: "info",
    description: "The monitoring session is connecting to the worker.",
  },
  calibrating: {
    label: "Calibrating",
    tone: "warning",
    description: "The system is collecting calibration frames.",
  },
  monitoring: {
    label: "Monitoring",
    tone: "success",
    description: "Monitoring is active.",
  },
  disconnected: {
    label: "Disconnected",
    tone: "warning",
    description: "The connection to the monitoring worker ended.",
  },
  failed: {
    label: "Failed",
    tone: "danger",
    description: "The monitoring session failed.",
  },
  ended: {
    label: "Ended",
    tone: "neutral",
    description: "The monitoring session is closed.",
  },
};

export const CALIBRATION_STATUS_PRESENTATION: Record<
  MonitoringCalibrationStatus,
  StatusPresentation
> = {
  not_started: {
    label: "Not started",
    tone: "neutral",
    description: "Calibration has not started.",
  },
  collecting: {
    label: "Collecting",
    tone: "warning",
    description: "The system is collecting calibration frames.",
  },
  calibrated: {
    label: "Calibrated",
    tone: "success",
    description: "Camera calibration is ready.",
  },
  failed: {
    label: "Failed",
    tone: "danger",
    description: "Camera calibration failed.",
  },
};

export const REVIEW_STATUS_PRESENTATION: Record<
  ReviewDecision,
  StatusPresentation
> = {
  no_issue: {
    label: "No issue",
    tone: "success",
    description: "The observation does not need follow-up.",
  },
  needs_attention: {
    label: "Needs attention",
    tone: "warning",
    description: "A supervisor should follow up on this observation.",
  },
  inconclusive: {
    label: "Inconclusive",
    tone: "neutral",
    description: "The available evidence is not enough to decide.",
  },
};

const STATUS_PRESENTATIONS: Record<
  StatusCategory,
  Record<string, StatusPresentation>
> = {
  user: USER_STATUS_PRESENTATION,
  exam: EXAM_STATUS_PRESENTATION,
  examSession: EXAM_SESSION_STATUS_PRESENTATION,
  participant: PARTICIPANT_STATUS_PRESENTATION,
  monitoring: MONITORING_STATUS_PRESENTATION,
  calibration: CALIBRATION_STATUS_PRESENTATION,
  review: REVIEW_STATUS_PRESENTATION,
};

/**
 * Resolve a backend status value to a label and semantic tone.
 * Unknown or empty values fall back to a neutral presentation and keep the
 * raw value as the label so new backend statuses are never hidden.
 */
export function getStatusPresentation(
  category: StatusCategory,
  value: string | null | undefined
): StatusPresentation {
  if (typeof value !== "string" || value.length === 0) {
    return { label: "Unknown", tone: "neutral" };
  }
  const known = STATUS_PRESENTATIONS[category][value];
  if (known) return known;
  return { label: value, tone: "neutral" };
}

export function statusLabel(
  category: StatusCategory,
  value: string | null | undefined
) {
  return getStatusPresentation(category, value).label;
}

export function statusTone(
  category: StatusCategory,
  value: string | null | undefined
) {
  return getStatusPresentation(category, value).tone;
}
