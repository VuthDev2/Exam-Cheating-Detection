import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MonitoringDetail } from "@/features/monitoring/monitoring-detail";
import { jsonResponse, renderWithQuery } from "@/test/query";
import {
  EXAM_SESSION_ID,
  MONITORING_SESSION_ID,
  makeEvent,
  makeExam,
  makeExamSession,
  makeMonitoringSession,
  makeParticipant,
  makeStudent,
  page,
} from "./fixtures";
import type { MonitoringSession } from "@/types";

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

function setupDetailFetch(options: {
  session: () => MonitoringSession;
  events?: ReturnType<typeof makeEvent>[];
  onStop?: () => void;
}) {
  const events = options.events ?? [makeEvent(1), makeEvent(2)];
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    if (url.includes("/monitoring-sessions") && url.includes("/events")) {
      if (url.includes("limit=1")) {
        return jsonResponse(page(events.slice(0, 1), events.length, 1, 0));
      }
      return jsonResponse(
        page(events, events.length, 5, 0)
      );
    }
    if (
      url.endsWith(`/monitoring-sessions/${MONITORING_SESSION_ID}/stop`) &&
      method === "POST"
    ) {
      options.onStop?.();
      return jsonResponse({
        monitoring_session: options.session(),
        worker_available: false,
        worker_state: "unavailable",
        result: "stopped",
      });
    }
    if (url.endsWith(`/monitoring-sessions/${MONITORING_SESSION_ID}`)) {
      return jsonResponse(options.session());
    }
    if (url.includes("/participants")) {
      return jsonResponse([makeParticipant()]);
    }
    if (url.includes("/users/student-1")) {
      return jsonResponse(makeStudent());
    }
    if (url.includes("/users?")) {
      return jsonResponse([makeStudent()]);
    }
    if (url.endsWith("/exams/exam-1")) {
      return jsonResponse(makeExam());
    }
    if (url.endsWith(`/exam-sessions/${EXAM_SESSION_ID}`)) {
      return jsonResponse(makeExamSession());
    }
    throw new Error(`Unexpected request: ${method} ${url}`);
  });
}

describe("MonitoringDetail", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows lifecycle, worker, camera, participant, and recent event state", async () => {
    vi.stubGlobal(
      "fetch",
      setupDetailFetch({
        session: () => makeMonitoringSession(),
        events: [
          makeEvent(1),
          makeEvent(2, {
            event_type: "MULTIPLE_FACES",
            description: "Multiple faces detected in the camera frame.",
            face_count: 2,
            confidence: 0.8,
          }),
        ],
      })
    );

    renderWithQuery(
      <MonitoringDetail
        monitoringSessionId={MONITORING_SESSION_ID}
        examSessionId={EXAM_SESSION_ID}
      />
    );

    expect(
      await screen.findByRole("heading", { name: "Monitoring session" })
    ).toBeInTheDocument();
    expect(screen.getByText("Monitoring")).toBeInTheDocument();
    expect(screen.getByText("Calibrated")).toBeInTheDocument();
    expect(screen.getByText("Running")).toBeInTheDocument();
    expect(screen.getAllByText("Not reported by the backend")).toHaveLength(2);
    expect(screen.getByText("Not connected")).toBeInTheDocument();

    expect(await screen.findByText("Student One")).toBeInTheDocument();
    expect(screen.getByText("student1@example.com")).toBeInTheDocument();
    expect(screen.getByText("Joined")).toBeInTheDocument();
    expect(await screen.findByText(/Algebra Midterm/)).toBeInTheDocument();

    expect(
      await screen.findByText("Multiple faces detected in the camera frame.")
    ).toBeInTheDocument();
    expect(screen.getByText("Observation 1")).toBeInTheDocument();
    expect(screen.getByText(/Confidence: 0\.8/)).toBeInTheDocument();
    expect(
      screen.getByText(/Confidence: Not provided/)
    ).toBeInTheDocument();

    expect(
      screen.getByRole("link", { name: "Open event review" })
    ).toHaveAttribute(
      "href",
      `/admin/events?exam_session_id=${EXAM_SESSION_ID}&monitoring_session_id=${MONITORING_SESSION_ID}`
    );
  });

  it("stops a monitoring session after confirmation", async () => {
    let current = makeMonitoringSession();
    let stopCalled = false;
    vi.stubGlobal(
      "fetch",
      setupDetailFetch({
        session: () => current,
        onStop: () => {
          stopCalled = true;
          current = makeMonitoringSession({
            status: "disconnected",
            worker_available: false,
            worker_state: "unavailable",
            ended_at: "2026-12-20T09:50:00Z",
          });
        },
      })
    );
    const user = userEvent.setup();

    renderWithQuery(
      <MonitoringDetail
        monitoringSessionId={MONITORING_SESSION_ID}
        examSessionId={EXAM_SESSION_ID}
      />
    );
    await screen.findByRole("heading", { name: "Monitoring session" });

    await user.click(screen.getByRole("button", { name: "Stop session" }));
    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getByRole("heading", {
        name: "Stop monitoring session",
      })
    ).toBeInTheDocument();
    await user.click(
      within(dialog).getByRole("button", { name: "Stop session" })
    );

    await waitFor(() => {
      expect(stopCalled).toBe(true);
    });
    expect(
      await screen.findByText("Worker stopped and session disconnected.")
    ).toBeInTheDocument();
    expect(await screen.findByText("Disconnected")).toBeInTheDocument();
  });

  it("shows unavailable participant context when exam session is missing", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/events")) {
          return jsonResponse(page([], 0, 1, 0));
        }
        if (url.endsWith(`/monitoring-sessions/${MONITORING_SESSION_ID}`)) {
          return jsonResponse(makeMonitoringSession());
        }
        throw new Error(`Unexpected request: ${url}`);
      })
    );

    renderWithQuery(
      <MonitoringDetail monitoringSessionId={MONITORING_SESSION_ID} />
    );

    expect(
      await screen.findByText(/Participant and exam session context was not provided/)
    ).toBeInTheDocument();
    expect(
      await screen.findByText("No persisted events")
    ).toBeInTheDocument();
  });

  it("shows a permission error state", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse(
          { error: { code: "forbidden", message: "Insufficient permissions." } },
          403
        )
      )
    );
    renderWithQuery(
      <MonitoringDetail
        monitoringSessionId={MONITORING_SESSION_ID}
        examSessionId={EXAM_SESSION_ID}
      />
    );

    expect(
      await screen.findByText(
        "You do not have permission to perform this action."
      )
    ).toBeInTheDocument();
  });
});
