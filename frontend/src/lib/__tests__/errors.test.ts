import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";

describe("getApiErrorMessage", () => {
  it.each([
    ["exam_not_published", "This exam is not open yet."],
    ["session_not_running", "This session has not started yet."],
    [
      "session_terminal",
      "This session has ended. No further actions are available.",
    ],
    ["participant_not_joined", "Join the session before you continue."],
    ["participant_absent", "You are marked absent for this session."],
    [
      "monitoring_notice_not_acknowledged",
      "Acknowledge the monitoring notice first.",
    ],
    ["monitoring_ended", "Monitoring has ended for this session."],
    [
      "monitoring_worker_unavailable",
      "Monitoring is temporarily unavailable. Try again in a moment.",
    ],
  ])("maps student error code %s to plain wording", (code, expected) => {
    const error = new ApiError("Backend internal message.", 409, code);
    expect(getApiErrorMessage(error)).toBe(expected);
  });

  it("maps worker unavailability by code even though the status is 503", () => {
    const error = new ApiError(
      "Worker instance failed.",
      503,
      "monitoring_worker_unavailable"
    );
    expect(getApiErrorMessage(error)).toBe(
      "Monitoring is temporarily unavailable. Try again in a moment."
    );
  });

  it.each([
    ["exam_archived", "This exam is archived and read-only."],
    [
      "exam_not_deletable",
      "This exam cannot be deleted. Published and archived exams are kept as history.",
    ],
    [
      "invalid_status_transition",
      "This action is not allowed from the current state. Refresh to see the latest state.",
    ],
    [
      "supervisor_has_active_assignments",
      "This supervisor still has active session assignments. Unassign the supervisor first.",
    ],
    ["forbidden", "You do not have permission to perform this action."],
  ])("maps staff workflow conflict code %s to plain wording", (code, expected) => {
    const error = new ApiError("Backend internal message.", 409, code);
    expect(getApiErrorMessage(error)).toBe(expected);
  });

  it("keeps generic fallbacks when no student code applies", () => {
    expect(getApiErrorMessage(new ApiError("Nope", 0, "network_error"))).toBe(
      "Cannot reach the server. Check your connection and try again."
    );
    expect(getApiErrorMessage(new ApiError("Expired", 401))).toBe(
      "Your session expired. Sign in again."
    );
    expect(getApiErrorMessage(new ApiError("Forbidden", 403))).toBe(
      "You do not have permission to perform this action."
    );
    expect(getApiErrorMessage(new ApiError("Crash", 500))).toBe(
      "The server could not complete the request. Try again later."
    );
    expect(getApiErrorMessage(new Error("unknown"), "Try again.")).toBe(
      "Try again."
    );
  });
});
