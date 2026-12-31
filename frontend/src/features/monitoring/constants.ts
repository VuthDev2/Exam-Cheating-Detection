import {
  CALIBRATION_STATUS_PRESENTATION,
  MONITORING_STATUS_PRESENTATION,
  REVIEW_STATUS_PRESENTATION,
  getStatusPresentation,
  type StatusTone,
} from "@/lib/status";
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
  pending: MONITORING_STATUS_PRESENTATION.pending.label,
  connecting: MONITORING_STATUS_PRESENTATION.connecting.label,
  calibrating: MONITORING_STATUS_PRESENTATION.calibrating.label,
  monitoring: MONITORING_STATUS_PRESENTATION.monitoring.label,
  disconnected: MONITORING_STATUS_PRESENTATION.disconnected.label,
  failed: MONITORING_STATUS_PRESENTATION.failed.label,
  ended: MONITORING_STATUS_PRESENTATION.ended.label,
};

/** Derived from the shared status map. Use `statusTone("monitoring", status)`. */
export const MONITORING_STATUS_BADGE_VARIANT: Record<
  MonitoringSessionStatus,
  StatusTone
> = {
  pending: MONITORING_STATUS_PRESENTATION.pending.tone,
  connecting: MONITORING_STATUS_PRESENTATION.connecting.tone,
  calibrating: MONITORING_STATUS_PRESENTATION.calibrating.tone,
  monitoring: MONITORING_STATUS_PRESENTATION.monitoring.tone,
  disconnected: MONITORING_STATUS_PRESENTATION.disconnected.tone,
  failed: MONITORING_STATUS_PRESENTATION.failed.tone,
  ended: MONITORING_STATUS_PRESENTATION.ended.tone,
};

export function monitoringStatusLabel(status: string) {
  return getStatusPresentation("monitoring", status).label;
}

/** Returns the semantic tone for the monitoring status. */
export function monitoringStatusBadgeVariant(status: string) {
  return getStatusPresentation("monitoring", status).tone;
}

export function calibrationStatusLabel(status: string) {
  return getStatusPresentation("calibration", status).label;
}

/** Returns the semantic tone for the calibration status. */
export function calibrationStatusBadgeVariant(status: string) {
  return getStatusPresentation("calibration", status).tone;
}

export const CALIBRATION_STATUS_LABELS: Record<
  MonitoringCalibrationStatus,
  string
> = {
  not_started: CALIBRATION_STATUS_PRESENTATION.not_started.label,
  collecting: CALIBRATION_STATUS_PRESENTATION.collecting.label,
  calibrated: CALIBRATION_STATUS_PRESENTATION.calibrated.label,
  failed: CALIBRATION_STATUS_PRESENTATION.failed.label,
};

export const CALIBRATION_STATUS_BADGE_VARIANT: Record<
  MonitoringCalibrationStatus,
  StatusTone
> = {
  not_started: CALIBRATION_STATUS_PRESENTATION.not_started.tone,
  collecting: CALIBRATION_STATUS_PRESENTATION.collecting.tone,
  calibrated: CALIBRATION_STATUS_PRESENTATION.calibrated.tone,
  failed: CALIBRATION_STATUS_PRESENTATION.failed.tone,
};

/** Head yaw above this many degrees counts as turned away. */
export const HEAD_TURN_THRESHOLD_DEGREES = 25;

/** Eye-gaze distance from screen center that counts as looking away. */
export const GAZE_DEVIATION_THRESHOLD = 0.1;

export const EVENT_TYPES: readonly MonitoringEventType[] = [
  "NO_FACE_DETECTED",
  "MULTIPLE_FACES",
  "HEAD_ORIENTATION_CHANGE",
  "EYE_MOVEMENT",
  "MOUTH_MOVEMENT",
  "PROHIBITED_OBJECT",
  "VOICE_DETECTED",
  "TAB_SWITCH",
  "WINDOW_BLUR",
  "FOCUS_LOSS",
];

export const EVENT_TYPE_LABELS: Record<MonitoringEventType, string> = {
  NO_FACE_DETECTED: "No face detected",
  MULTIPLE_FACES: "Multiple faces",
  HEAD_ORIENTATION_CHANGE: "Head orientation change",
  EYE_MOVEMENT: "Eye movement",
  MOUTH_MOVEMENT: "Mouth movement",
  PROHIBITED_OBJECT: "Prohibited object",
  VOICE_DETECTED: "Voice / whispering",
  TAB_SWITCH: "Tab switch",
  WINDOW_BLUR: "Window blur",
  FOCUS_LOSS: "Focus loss",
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
  no_issue: REVIEW_STATUS_PRESENTATION.no_issue.label,
  needs_attention: REVIEW_STATUS_PRESENTATION.needs_attention.label,
  inconclusive: REVIEW_STATUS_PRESENTATION.inconclusive.label,
};

export const REVIEW_DECISION_BADGE_VARIANT: Record<
  ReviewDecision,
  StatusTone
> = {
  no_issue: REVIEW_STATUS_PRESENTATION.no_issue.tone,
  needs_attention: REVIEW_STATUS_PRESENTATION.needs_attention.tone,
  inconclusive: REVIEW_STATUS_PRESENTATION.inconclusive.tone,
};

export function reviewDecisionLabel(decision: string) {
  return getStatusPresentation("review", decision).label;
}

/** Returns the semantic tone for the review decision. */
export function reviewDecisionBadgeVariant(decision: string) {
  return getStatusPresentation("review", decision).tone;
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
