import type { BadgeProps } from "@/components/ui/badge";
import type {
  MonitoringCalibrationStatus,
  MonitoringEventType,
  MonitoringSessionStatus,
  ReviewDecision,
} from "@/types";

export const MONITORING_STATUSES: readonly MonitoringSessionStatus[] = [
  "pending",
  "connecting",
  "calibrating",
  "monitoring",
  "disconnected",
  "failed",
  "ended",
];

export const MONITORING_STATUS_LABELS: Record<
  MonitoringSessionStatus,
  string
> = {
  pending: "Pending",
  connecting: "Connecting",
  calibrating: "Calibrating",
  monitoring: "Monitoring",
  disconnected: "Disconnected",
  failed: "Failed",
  ended: "Ended",
};

export const MONITORING_STATUS_BADGE_VARIANT: Record<
  MonitoringSessionStatus,
  BadgeProps["variant"]
> = {
  pending: "default",
  connecting: "primary",
  calibrating: "warning",
  monitoring: "success",
  disconnected: "warning",
  failed: "danger",
  ended: "default",
};

export function monitoringStatusLabel(status: string) {
  return (
    MONITORING_STATUS_LABELS[status as MonitoringSessionStatus] ?? status
  );
}

export function monitoringStatusBadgeVariant(status: string) {
  return (
    MONITORING_STATUS_BADGE_VARIANT[status as MonitoringSessionStatus] ??
    "default"
  );
}

export const CALIBRATION_STATUS_LABELS: Record<
  MonitoringCalibrationStatus,
  string
> = {
  not_started: "Not started",
  collecting: "Collecting",
  calibrated: "Calibrated",
  failed: "Failed",
};

export const CALIBRATION_STATUS_BADGE_VARIANT: Record<
  MonitoringCalibrationStatus,
  BadgeProps["variant"]
> = {
  not_started: "default",
  collecting: "warning",
  calibrated: "success",
  failed: "danger",
};

export function calibrationStatusLabel(status: string) {
  return (
    CALIBRATION_STATUS_LABELS[status as MonitoringCalibrationStatus] ?? status
  );
}

export function calibrationStatusBadgeVariant(status: string) {
  return (
    CALIBRATION_STATUS_BADGE_VARIANT[
      status as MonitoringCalibrationStatus
    ] ?? "default"
  );
}

export const EVENT_TYPES: readonly MonitoringEventType[] = [
  "NO_FACE_DETECTED",
  "MULTIPLE_FACES",
  "HEAD_ORIENTATION_CHANGE",
  "EYE_MOVEMENT",
  "MOUTH_MOVEMENT",
];

export const EVENT_TYPE_LABELS: Record<MonitoringEventType, string> = {
  NO_FACE_DETECTED: "No face detected",
  MULTIPLE_FACES: "Multiple faces",
  HEAD_ORIENTATION_CHANGE: "Head orientation change",
  EYE_MOVEMENT: "Eye movement",
  MOUTH_MOVEMENT: "Mouth movement",
};


export function eventTypeLabel(eventType: string) {
  return EVENT_TYPE_LABELS[eventType as MonitoringEventType] ?? eventType;
}

export const REVIEW_DECISIONS: readonly ReviewDecision[] = [
  "no_issue",
  "needs_attention",
  "inconclusive",
];

export const REVIEW_DECISION_LABELS: Record<ReviewDecision, string> = {
  no_issue: "No issue",
  needs_attention: "Needs attention",
  inconclusive: "Inconclusive",
};

export const REVIEW_DECISION_BADGE_VARIANT: Record<
  ReviewDecision,
  BadgeProps["variant"]
> = {
  no_issue: "success",
  needs_attention: "warning",
  inconclusive: "default",
};

export function reviewDecisionLabel(decision: string) {
  return REVIEW_DECISION_LABELS[decision as ReviewDecision] ?? decision;
}

export function reviewDecisionBadgeVariant(decision: string) {
  return (
    REVIEW_DECISION_BADGE_VARIANT[decision as ReviewDecision] ?? "default"
  );
}

export const STOP_RESULT_LABELS: Record<string, string> = {
  stopped: "Worker stopped and session disconnected.",
  already_stopped: "Worker was already stopped. Session marked disconnected.",
  already_ended: "Session was already ended.",
  worker_not_found: "No active worker was found. Session marked disconnected.",
  timeout: "Worker stop timed out. Session state may not be final.",
  failed: "Worker stop failed. Check the session state.",
};

export function stopResultMessage(result: string) {
  return STOP_RESULT_LABELS[result] ?? `Stop result: ${result}`;
}
