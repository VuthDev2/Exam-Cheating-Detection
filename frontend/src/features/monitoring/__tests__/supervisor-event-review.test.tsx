import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SupervisorEventReview } from "@/features/monitoring/supervisor-event-review";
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

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

function setupFetch() {
  const events = [makeEvent(1)];
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    if (url.includes("/monitoring-sessions") && url.includes("/events")) {
      return jsonResponse(page(events, events.length, 10, 0));
    }
    if (
      url.endsWith(`/monitoring-sessions/${MONITORING_SESSION_ID}/reviews`) &&
      method === "POST"
    ) {
      return jsonResponse(
        {
          id: "review-new",
          monitoring_session_id: MONITORING_SESSION_ID,
          monitoring_event_id: "event-1",
          reviewer_id: "sup-1",
          decision: "no_issue",
          notes: null,
          created_at: "2026-12-20T09:31:00Z",
        },
        201
      );
    }
    if (url.includes("/reviews")) {
      return jsonResponse(page([], 0, 100, 0));
    }
    if (url.endsWith(`/monitoring-sessions/${MONITORING_SESSION_ID}`)) {
      return jsonResponse(makeMonitoringSession());
    }
    if (url.includes("/exam-sessions?limit=1")) {
      return jsonResponse(page([makeExamSession()], 1, 1, 0));
    }
    if (
      url.includes(`/exam-sessions/${EXAM_SESSION_ID}/monitoring-sessions`)
    ) {
      return jsonResponse(page([makeMonitoringSession()], 1, 100, 0));
    }
    if (url.includes("/participants")) {
      return jsonResponse([makeParticipant()]);
    }
    if (url.endsWith(`/exam-sessions/${EXAM_SESSION_ID}`)) {
      return jsonResponse(makeExamSession());
    }
    if (url.includes("/exam-sessions")) {
      return jsonResponse(page([makeExamSession()], 1, 100, 0));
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
    if (url.includes("/exams")) {
      return jsonResponse(page([makeExam()], 1, 100, 0));
    }
    throw new Error(`Unexpected request: ${method} ${url}`);
  });
}

describe("SupervisorEventReview", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows review controls and submits a decision", async () => {
    vi.stubGlobal("fetch", setupFetch());
    const user = userEvent.setup();

    renderWithQuery(
      <SupervisorEventReview
        initialExamSessionId={EXAM_SESSION_ID}
        initialMonitoringSessionId={MONITORING_SESSION_ID}
      />
    );

    expect(await screen.findByText("Observation 1")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Review" }));

    const d = await screen.findByRole("dialog");
    expect(d).toBeInTheDocument();

    await user.click(
      within(d).getByRole("button", { name: /submit review/i })
    );

    const confirm = await screen.findByRole("dialog");
    await user.click(
      within(confirm).getByRole("button", { name: /^submit$/i })
    );

    await waitFor(() => {
      expect(
        vi.mocked(fetch).mock.calls.some(([input, init]) => {
          return (
            String(input).includes("/reviews") &&
            (init as RequestInit)?.method === "POST"
          );
        })
      ).toBe(true);
    });
  });

  it("asks the backend to prioritize unreviewed events and filters by review status", async () => {
    vi.stubGlobal("fetch", setupFetch());
    const user = userEvent.setup();

    renderWithQuery(
      <SupervisorEventReview
        initialExamSessionId={EXAM_SESSION_ID}
        initialMonitoringSessionId={MONITORING_SESSION_ID}
      />
    );

    expect(await screen.findByText("Observation 1")).toBeInTheDocument();
    const eventRequests = () =>
      vi
        .mocked(fetch)
        .mock.calls.map(([input]) => String(input))
        .filter((url) => url.includes("/events?"));
    expect(eventRequests().some((url) => url.includes("prioritize_unreviewed=true"))).toBe(
      true
    );
    expect(
      await screen.findByText(/Unreviewed events are listed first/i)
    ).toBeInTheDocument();

    await user.click(
      screen.getByRole("combobox", { name: "Review status" })
    );
    await user.click(
      await screen.findByRole("option", { name: "Unreviewed only" })
    );

    await waitFor(() => {
      expect(
        eventRequests().some((url) => url.includes("review_status=unreviewed"))
      ).toBe(true);
    });
  });
});
