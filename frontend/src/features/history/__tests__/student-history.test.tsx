import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { StudentHistory } from "@/features/history/student-history";
import { jsonResponse, renderWithQuery } from "@/test/query";
import {
  makeContext,
  makeMonitoringSession,
  makeSession,
} from "@/test/student-fixtures";

function setupFetch({
  sessions = defaultSessions(),
  monitoring = defaultMonitoring(),
}: {
  sessions?: ReturnType<typeof makeSession>[];
  monitoring?: ReturnType<typeof makeMonitoringSession>[];
} = {}) {
  return vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith("/me/exam-sessions")) {
      return jsonResponse(sessions);
    }
    if (url.includes("/me/monitoring-sessions")) {
      return jsonResponse({
        items: monitoring,
        total: monitoring.length,
        limit: 10,
        offset: 0,
      });
    }
    if (url.includes("/exam-sessions/") && url.endsWith("/student-context")) {
      const id = url.split("/exam-sessions/")[1].split("/student-context")[0];
      const session = sessions.find((item) => item.id === id);
      const byId: Record<
        string,
        Parameters<typeof makeContext>[1]
      > = {
        "session-1": {
          title: "Data Structures Final",
          sessionStatus: "finished",
          joinStatus: "submitted",
          submittedAt: "2026-12-18T09:55:00Z",
          endedAt: "2026-12-18T10:00:00Z",
        },
        "session-2": {
          title: "Physics Quiz",
          sessionStatus: "cancelled",
          joinStatus: "invited",
          canJoin: false,
        },
        "session-3": {
          title: "Upcoming Ethics Exam",
          sessionStatus: "scheduled",
          joinStatus: "invited",
          canJoin: false,
        },
        "session-4": {
          title: "Algorithms Midterm",
          sessionStatus: "running",
          joinStatus: "submitted",
          submittedAt: "2026-12-20T09:30:00Z",
          canJoin: false,
        },
      };
      return jsonResponse(
        makeContext(id, {
          ...(byId[id] ?? {}),
          sessionStatus: session?.status ?? byId[id]?.sessionStatus,
          scheduledStart: session?.scheduled_start,
          scheduledEnd: session?.scheduled_end,
        })
      );
    }
    throw new Error(`Unexpected request: ${url}`);
  });
}

function defaultSessions() {
  return [
    makeSession({
      id: "session-3",
      status: "scheduled",
      scheduled_start: "2026-12-28T09:00:00Z",
      scheduled_end: "2026-12-28T10:00:00Z",
      started_at: null,
    }),
    makeSession({
      id: "session-4",
      status: "running",
      scheduled_start: "2026-12-20T09:00:00Z",
      scheduled_end: "2026-12-20T10:00:00Z",
    }),
    makeSession({
      id: "session-1",
      status: "finished",
      scheduled_start: "2026-12-18T09:00:00Z",
      scheduled_end: "2026-12-18T10:00:00Z",
      ended_at: "2026-12-18T10:00:00Z",
    }),
    makeSession({
      id: "session-2",
      status: "cancelled",
      scheduled_start: "2026-12-19T09:00:00Z",
      scheduled_end: "2026-12-19T10:00:00Z",
      started_at: null,
      ended_at: null,
    }),
  ];
}

function defaultMonitoring() {
  return [
    makeMonitoringSession({
      id: "monitoring-1",
      status: "ended",
      calibration_status: "calibrated",
    }),
    makeMonitoringSession({
      id: "monitoring-2",
      status: "failed",
      calibration_status: "failed",
      ended_at: null,
    }),
  ];
}

describe("StudentHistory", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows finished, cancelled, and submitted sessions with timestamps", async () => {
    vi.stubGlobal("fetch", setupFetch());
    renderWithQuery(<StudentHistory />);

    expect(
      await screen.findByRole("heading", { name: "Data Structures Final" })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Physics Quiz" })
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", { name: "Algorithms Midterm" })
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "Upcoming Ethics Exam" })
    ).not.toBeInTheDocument();
    expect(screen.getAllByText(/^Submitted /).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("Cancelled").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("Finished").length).toBeGreaterThanOrEqual(1);
  });

  it("shows monitoring records in plain student language", async () => {
    vi.stubGlobal("fetch", setupFetch());
    renderWithQuery(<StudentHistory />);

    const monitoringHeading = await screen.findByRole("heading", {
      name: "Monitoring records",
    });
    expect(monitoringHeading).toBeInTheDocument();
    expect(
      (await screen.findAllByText("Monitoring record")).length
    ).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("Ended").length).toBeGreaterThanOrEqual(1);
    expect(
      screen.getAllByText("Needs attention").length
    ).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("Ready").length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText(/worker/i)).not.toBeInTheDocument();
  });

  it("shows empty states when history is empty", async () => {
    vi.stubGlobal("fetch", setupFetch({ sessions: [], monitoring: [] }));
    renderWithQuery(<StudentHistory />);

    expect(
      await screen.findByText("No past sessions yet")
    ).toBeInTheDocument();
    expect(
      await screen.findByText("No monitoring records yet")
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Go to My exams" })
    ).toHaveAttribute("href", "/student/exams");
  });

  it("shows an error state when history fails to load", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse(
          { error: { code: "server_error", message: "Server unavailable." } },
          500
        )
      )
    );
    renderWithQuery(<StudentHistory />);

    await waitFor(() => {
      expect(screen.getAllByRole("alert").length).toBeGreaterThanOrEqual(1);
    });
  });
});
