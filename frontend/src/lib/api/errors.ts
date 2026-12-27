import { ApiError } from "@/lib/api";

/**
 * Student-facing messages for stable backend error codes (UX-2E contract).
 */
const STUDENT_ERROR_MESSAGES: Record<string, string> = {
  exam_not_published: "This exam is not open yet.",
  session_not_running: "This session has not started yet.",
  session_terminal: "This session has ended. No further actions are available.",
  participant_not_joined: "Join the session before you continue.",
  participant_absent: "You are marked absent for this session.",
  monitoring_notice_not_acknowledged:
    "Acknowledge the monitoring notice first.",
  monitoring_ended: "Monitoring has ended for this session.",
  monitoring_worker_unavailable:
    "Monitoring is temporarily unavailable. Try again in a moment.",
  join_window_closed: "Joining is not available at this time.",
  monitoring_already_active: "Monitoring is already running.",
  monitoring_not_active:
    "Start camera monitoring before you open the exam attempt.",
  attempt_expired: "The attempt time has ended. You can no longer change answers.",
  attempt_not_active: "This attempt is closed. You can no longer change answers.",
};

/**
 * Staff-facing messages for workflow conflict codes. These explain the
 * current state without exposing internal details.
 */
const STAFF_ERROR_MESSAGES: Record<string, string> = {
  exam_archived: "This exam is archived and read-only.",
  exam_not_deletable:
    "This exam cannot be deleted. Published and archived exams are kept as history.",
  invalid_status_transition:
    "This action is not allowed from the current state. Refresh to see the latest state.",
  supervisor_has_active_assignments:
    "This supervisor still has active session assignments. Unassign the supervisor first.",
  forbidden: "You do not have permission to perform this action.",
};

export function getApiErrorMessage(error: unknown, fallback?: string) {
  if (error instanceof ApiError) {
    const codeMessage = error.code
      ? STAFF_ERROR_MESSAGES[error.code] ?? STUDENT_ERROR_MESSAGES[error.code]
      : undefined;
    if (codeMessage) {
      return codeMessage;
    }
    if (error.status === 0) {
      return "Cannot reach the server. Check your connection and try again.";
    }
    if (error.status === 401) {
      return "Your session expired. Sign in again.";
    }
    if (error.status === 403) {
      return "You do not have permission to perform this action.";
    }
    if (error.status >= 500) {
      return "The server could not complete the request. Try again later.";
    }
    return error.message;
  }
  return fallback ?? "Unable to complete the request.";
}
