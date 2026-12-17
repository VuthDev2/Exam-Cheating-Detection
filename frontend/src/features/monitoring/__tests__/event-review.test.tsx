import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { EventReview } from "@/features/monitoring/event-review";
import { jsonResponse, renderWithQuery } from "@/test/query";
import {
  EXAM_SESSION_ID,
  MONITORING_SESSION_ID,
  makeEvent,
  makeExam,
  makeExamSession,
  makeMonitoringSession,
  makeParticipant,
  makeReview,
  makeStudent,
  page,
} from "./fixtures";
import type { MonitoringEvent, SupervisorReview } from "@/types";

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

function setupEventFetch(options: {
  events: () => MonitoringEvent[];
  eventsTotal?: () => number;
  reviews?: SupervisorReview[];
}) {
  const reviews = options.reviews ?? [];
  return vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.includes("/monitoring-sessions") && url.includes("/events")) {
      const params = new URL(url, "http://localhost").searchParams;
      const limit = Number(params.get("limit") ?? 10);
      const offset = Number(params.get("offset") ?? 0);
      const eventType = params.get("event_type");
      let all = options.events();
      if (eventType) {
        all = all.filter((event) => event.event_type === eventType);
      }
      const total = options.eventsTotal ? options.eventsTotal() : all.length;
      return jsonResponse(
        page(all.slice(offset, offset + limit), total, limit, offset)
      );
    }
    if (url.includes("/reviews")) {
      return jsonResponse(page(reviews, reviews.length, 100, 0));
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
    throw new Error(`Unexpected request: ${url}`);
  });
}

describe("EventReview", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("lists events, separates supervisor reviews, filters, and opens details", async () => {
    const events = [
      makeEvent(1),
      makeEvent(2, {
        event_type: "MULTIPLE_FACES",
        description: "Observation 2",
        face_count: 2,
      }),
    ];
    const reviews = [
      makeReview(),
      makeReview({
        id: "review-2",
        monitoring_event_id: null,
        decision: "no_issue",
        notes: "Session-level check complete.",
      }),
    ];
    const fetchMock = setupEventFetch({
      events: () => events,
      reviews,
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    renderWithQuery(
      <EventReview
        initialExamSessionId={EXAM_SESSION_ID}
        initialMonitoringSessionId={MONITORING_SESSION_ID}
      />
    );

    expect(
      await screen.findByText(/Events are automated observations, not proof of misconduct/)
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Real-time updates are not available/)
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("link", { name: "Open monitoring session" })
    ).toHaveAttribute(
      "href",
      `/admin/monitoring/${MONITORING_SESSION_ID}?exam_session_id=${EXAM_SESSION_ID}`
    );

    expect(await screen.findByText("Observation 1")).toBeInTheDocument();
    expect(screen.getByText("Observation 2")).toBeInTheDocument();
    expect(screen.getAllByText("Student One").length).toBeGreaterThan(0);

    const rowOne = screen.getByText("Observation 1").closest("tr")!;
    const rowTwo = screen.getByText("Observation 2").closest("tr")!;
    expect(within(rowOne).getByText("Needs attention")).toBeInTheDocument();
    expect(within(rowTwo).getByText("Not reviewed")).toBeInTheDocument();
    expect(within(rowOne).getByText("0")).toBeInTheDocument();
    expect(within(rowTwo).getByText("2")).toBeInTheDocument();

    expect(
      await screen.findByText("Follow up with the student.")
    ).toBeInTheDocument();
    expect(
      screen.getByText("Session-level check complete.")
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Administrator accounts cannot create or change reviews/)
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /create review/i })
    ).not.toBeInTheDocument();

    await user.click(within(rowOne).getByRole("button", { name: "View" }));
    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getByRole("heading", { name: "Event observation" })
    ).toBeInTheDocument();
    expect(
      within(dialog).getByText("Automated detection, not a human decision.")
    ).toBeInTheDocument();
    expect(
      within(dialog).getByText(/does not label the student as cheating/)
    ).toBeInTheDocument();
    expect(
      within(dialog).getByText("Follow up with the student.")
    ).toBeInTheDocument();
    expect(
      within(dialog).getByRole("link", { name: "Open monitoring session" })
    ).toHaveAttribute(
      "href",
      `/admin/monitoring/${MONITORING_SESSION_ID}?exam_session_id=${EXAM_SESSION_ID}`
    );
    expect(
      within(dialog).queryByRole("button", { name: /create review/i })
    ).not.toBeInTheDocument();
    const closeButtons = within(dialog).getAllByRole("button", {
      name: "Close",
    });
    await user.click(closeButtons[closeButtons.length - 1]);

    await user.click(screen.getByRole("combobox", { name: "Event type" }));
    await user.click(screen.getByRole("option", { name: "Multiple faces" }));

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([input]) =>
          String(input).includes("event_type=MULTIPLE_FACES")
        )
      ).toBe(true);
    });
    expect(await screen.findByText("Observation 2")).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.queryByText("Observation 1")).not.toBeInTheDocument();
    });
  });

  it("paginates events", async () => {
    const events = Array.from({ length: 11 }, (_, index) =>
      makeEvent(index + 1, {
        description: `Observation ${index + 1}`,
      })
    );
    vi.stubGlobal(
      "fetch",
      setupEventFetch({
        events: () => events,
        eventsTotal: () => 11,
        reviews: [],
      })
    );
    const user = userEvent.setup();

    renderWithQuery(
      <EventReview
        initialExamSessionId={EXAM_SESSION_ID}
        initialMonitoringSessionId={MONITORING_SESSION_ID}
      />
    );

    expect(await screen.findByText("Observation 1")).toBeInTheDocument();
    expect(screen.getByText("Page 1 of 2")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Next page" }));
    expect(await screen.findByText("Observation 11")).toBeInTheDocument();
    expect(screen.getByText("Page 2 of 2")).toBeInTheDocument();
  });

  it("shows empty selection, zero events, and no reviews states", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/exams")) {
          return jsonResponse(page([], 0, 100, 0));
        }
        if (url.includes("/exam-sessions")) {
          return jsonResponse(page([], 0, 100, 0));
        }
        throw new Error(`Unexpected request: ${url}`);
      })
    );
    const emptySelection = renderWithQuery(<EventReview />);
    expect(
      (
        await screen.findAllByRole("heading", {
          name: "Select a monitoring session",
        })
      ).length
    ).toBeGreaterThan(0);
    expect(
      screen.getAllByText(/Select an exam session first/).length
    ).toBeGreaterThan(0);
    emptySelection.unmount();

    vi.stubGlobal(
      "fetch",
      setupEventFetch({ events: () => [], reviews: [] })
    );
    renderWithQuery(
      <EventReview
        initialExamSessionId={EXAM_SESSION_ID}
        initialMonitoringSessionId={MONITORING_SESSION_ID}
      />
    );

    expect(await screen.findByText("No persisted events")).toBeInTheDocument();
    expect(
      screen.getByText(
        "The backend returned zero events for this monitoring session."
      )
    ).toBeInTheDocument();
    expect(
      await screen.findByText("No supervisor reviews recorded")
    ).toBeInTheDocument();
    expect(
      screen.getByText("No human decision is recorded for this monitoring session.")
    ).toBeInTheDocument();
  });

  it("shows permission errors", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse(
          { error: { code: "forbidden", message: "Insufficient permissions." } },
          403
        )
      )
    );
    renderWithQuery(<EventReview />);

    expect(
      (await screen.findAllByText(
        "You do not have permission to perform this action."
      )).length
    ).toBeGreaterThan(0);
  });
});
