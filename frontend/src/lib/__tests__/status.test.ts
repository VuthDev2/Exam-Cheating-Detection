import { describe, expect, it } from "vitest";
import {
  CALIBRATION_STATUS_PRESENTATION,
  EXAM_SESSION_STATUS_PRESENTATION,
  EXAM_STATUS_PRESENTATION,
  MONITORING_STATUS_PRESENTATION,
  PARTICIPANT_STATUS_PRESENTATION,
  REVIEW_STATUS_PRESENTATION,
  USER_STATUS_PRESENTATION,
  getStatusPresentation,
  statusLabel,
  statusTone,
} from "@/lib/status";

describe("status presentation", () => {
  it("covers every backend status per category", () => {
    expect(Object.keys(USER_STATUS_PRESENTATION)).toEqual([
      "active",
      "disabled",
    ]);
    expect(Object.keys(EXAM_STATUS_PRESENTATION)).toEqual([
      "draft",
      "published",
      "archived",
    ]);
    expect(Object.keys(EXAM_SESSION_STATUS_PRESENTATION)).toEqual([
      "scheduled",
      "running",
      "finished",
      "cancelled",
    ]);
    expect(Object.keys(PARTICIPANT_STATUS_PRESENTATION)).toEqual([
      "invited",
      "joined",
      "submitted",
      "absent",
    ]);
    expect(Object.keys(MONITORING_STATUS_PRESENTATION)).toEqual([
      "pending",
      "connecting",
      "calibrating",
      "monitoring",
      "disconnected",
      "failed",
      "ended",
    ]);
    expect(Object.keys(CALIBRATION_STATUS_PRESENTATION)).toEqual([
      "not_started",
      "collecting",
      "calibrated",
      "failed",
    ]);
    expect(Object.keys(REVIEW_STATUS_PRESENTATION)).toEqual([
      "no_issue",
      "needs_attention",
      "inconclusive",
    ]);
  });

  it("maps known values to semantic tones", () => {
    expect(statusTone("user", "active")).toBe("success");
    expect(statusTone("exam", "draft")).toBe("warning");
    expect(statusTone("examSession", "cancelled")).toBe("danger");
    expect(statusTone("participant", "joined")).toBe("info");
    expect(statusTone("monitoring", "failed")).toBe("danger");
    expect(statusTone("calibration", "calibrated")).toBe("success");
    expect(statusTone("review", "inconclusive")).toBe("neutral");
    expect(statusLabel("examSession", "running")).toBe("Running");
  });

  it("does not merge unrelated categories", () => {
    // 'failed' exists in monitoring and calibration, but labels and
    // descriptions are looked up per category.
    const monitoring = getStatusPresentation("monitoring", "failed");
    const calibration = getStatusPresentation("calibration", "failed");
    expect(monitoring.description).not.toBe(calibration.description);

    // A calibration value is not a monitoring session status.
    expect(getStatusPresentation("monitoring", "calibrated")).toEqual({
      label: "calibrated",
      tone: "neutral",
    });
  });

  it("returns a safe neutral fallback for unknown values", () => {
    expect(getStatusPresentation("exam", "new_status")).toEqual({
      label: "new_status",
      tone: "neutral",
    });
    expect(getStatusPresentation("user", null)).toEqual({
      label: "Unknown",
      tone: "neutral",
    });
    expect(getStatusPresentation("user", "")).toEqual({
      label: "Unknown",
      tone: "neutral",
    });
  });
});
