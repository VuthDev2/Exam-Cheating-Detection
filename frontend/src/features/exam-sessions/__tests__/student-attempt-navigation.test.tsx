import { afterEach, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import { StudentSessionDetail } from "@/features/exam-sessions/student-session-detail";
import { jsonResponse, renderWithQuery } from "@/test/query";
import { makeContext, makeSession } from "@/test/student-fixtures";

function setupFetch(contextOverrides = {}) {
  const context = makeContext("session-1", {
    joinStatus: "joined",
    noticeAcknowledged: true,
    monitoringId: "monitoring-1",
    monitoringStatus: "monitoring",
    readiness: "active",
    canSubmit: true,
    ...contextOverrides,
  });
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    if (method === "GET" && url.endsWith("/exam-sessions/session-1/student-context")) {
      return jsonResponse(context);
    }
    if (method === "GET" && url.endsWith("/exam-sessions/session-1/participation")) {
      return jsonResponse({
        id: "participant-1",
        exam_session_id: "session-1",
        student_id: "student-1",
        join_status: context.participation.join_status,
        joined_at: context.participation.joined_at,
        submitted_at: context.participation.submitted_at,
        created_at: "2026-12-10T10:00:00Z",
        updated_at: "2026-12-10T10:00:00Z",
      });
    }
    if (method === "GET" && url.endsWith("/exam-sessions/session-1")) {
      return jsonResponse(makeSession({ status: "running" }));
    }
    if (url.includes("/monitoring-notice-acknowledgement")) {
      return jsonResponse({
        notice_version: "1",
        acknowledged: context.monitoring_notice.acknowledged,
        acknowledged_at: context.monitoring_notice.acknowledged_at,
      });
    }
    if (url.includes("/me/monitoring-sessions")) {
      return jsonResponse({ items: [], total: 0, limit: 20, offset: 0 });
    }
    throw new Error(`Unexpected request: ${method} ${url}`);
  });
}

describe("StudentSessionDetail attempt navigation", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.clearAllMocks();
    window.sessionStorage.clear();
  });

  it("shows Start exam when the backend permits it and no attempt exists", async () => {
    vi.stubGlobal("fetch", setupFetch({ canStartAttempt: true, attempt: null }));
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);

    const link = await screen.findByRole("link", { name: "Start exam" });
    expect(link).toHaveAttribute("href", "/student/exams/session-1/attempt");
  });

  it("hides Start exam when the backend does not permit it", async () => {
    vi.stubGlobal("fetch", setupFetch({ canStartAttempt: false, attempt: null }));
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);
    await screen.findByText("Monitoring active");
    expect(
      screen.queryByRole("link", { name: "Start exam" })
    ).not.toBeInTheDocument();
  });

  it("shows Resume exam for an active eligible attempt", async () => {
    vi.stubGlobal(
      "fetch",
      setupFetch({
        canStartAttempt: true,
        attempt: {
          id: "attempt-1",
          status: "in_progress",
          started_at: "2026-12-20T09:00:00Z",
          deadline: "2026-12-20T10:00:00Z",
          submitted_at: null,
        },
      })
    );
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);
    const link = await screen.findByRole("link", { name: "Resume exam" });
    expect(link).toHaveAttribute("href", "/student/exams/session-1/attempt");
  });

  it("does not show Resume exam when the backend denies eligibility", async () => {
    vi.stubGlobal(
      "fetch",
      setupFetch({
        canStartAttempt: false,
        attempt: {
          id: "attempt-1",
          status: "in_progress",
          started_at: "2026-12-20T09:00:00Z",
          deadline: "2026-12-20T10:00:00Z",
          submitted_at: null,
        },
      })
    );
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);
    await screen.findByText("Monitoring active");
    expect(
      screen.queryByRole("link", { name: "Resume exam" })
    ).not.toBeInTheDocument();
  });

  it("shows View exam attempt for a finalized attempt", async () => {
    vi.stubGlobal(
      "fetch",
      setupFetch({
        canStartAttempt: false,
        joinStatus: "submitted",
        submittedAt: "2026-12-20T09:45:00Z",
        readiness: "completed",
        monitoringStatus: "ended",
        attempt: {
          id: "attempt-1",
          status: "submitted",
          started_at: "2026-12-20T09:00:00Z",
          deadline: "2026-12-20T10:00:00Z",
          submitted_at: "2026-12-20T09:45:00Z",
        },
      })
    );
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);
    const link = await screen.findByRole("link", { name: "View exam attempt" });
    expect(link).toHaveAttribute("href", "/student/exams/session-1/attempt");
  });
});
