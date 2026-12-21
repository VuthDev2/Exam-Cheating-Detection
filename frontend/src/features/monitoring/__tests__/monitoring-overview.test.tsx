import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MonitoringOverview } from "@/features/monitoring/monitoring-overview";
import { jsonResponse, renderWithQuery } from "@/test/query";
import {
  EXAM_SESSION_ID,
  MONITORING_SESSION_ID,
  makeExam,
  makeExamSession,
  makeMonitoringSession,
  makeParticipant,
  makeStudent,
  page,
} from "./fixtures";
import type { MonitoringSession } from "@/types";

function baseFetch(
  monitoringHandler: (
    url: string,
    init?: RequestInit
  ) => Response | Promise<Response>
) {
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.includes("/monitoring-sessions")) {
      return monitoringHandler(url, init);
    }
    if (url.includes("/participants")) {
      return jsonResponse([makeParticipant()]);
    }
    if (url.includes("/users?")) {
      return jsonResponse([makeStudent()]);
    }
    if (url.includes("/exams")) {
      return jsonResponse(page([makeExam()], 1, 100, 0));
    }
    if (url.includes("/exam-sessions")) {
      return jsonResponse(page([makeExamSession()], 1, 100, 0));
    }
    throw new Error(`Unexpected request: ${url}`);
  });
}

describe("MonitoringOverview", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("loads monitoring sessions after selecting an exam session", async () => {
    const first = makeMonitoringSession();
    const second = makeMonitoringSession({
      id: "mon00002-bbbb",
      status: "disconnected",
      calibration_status: "failed",
      worker_available: false,
      worker_state: "unavailable",
      started_at: null,
      ended_at: "2026-12-20T09:40:00Z",
    });
    const fetchMock = baseFetch((url) => {
      if (url.includes("/exam-session-1/monitoring-sessions")) {
        return jsonResponse(page([first, second], 2, 10, 0));
      }
      throw new Error(`Unexpected monitoring request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    renderWithQuery(<MonitoringOverview />);

    expect(
      screen.getByText(
        "Saved monitoring sessions, lifecycle state, and worker availability."
      )
    ).toBeInTheDocument();
    expect(screen.getByText("Select an exam session")).toBeInTheDocument();

    const select = screen.getByRole("combobox", { name: "Exam session" });
    await waitFor(() => expect(select).not.toBeDisabled());
    await user.click(select);
    await user.click(
      await screen.findByRole("option", { name: /Algebra Midterm/ })
    );

    expect(await screen.findByText("mon00001…")).toBeInTheDocument();
    expect(screen.getByText("mon00002…")).toBeInTheDocument();
    expect(screen.getAllByText("Student One").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Monitoring").length).toBeGreaterThan(0);
    expect(screen.getByText("Calibrated")).toBeInTheDocument();
    expect(screen.getByText("Running")).toBeInTheDocument();
    expect(screen.getByText("Disconnected")).toBeInTheDocument();
    expect(screen.getByText("Unavailable")).toBeInTheDocument();
    expect(screen.getByText("Not started")).toBeInTheDocument();

    const viewLinks = screen.getAllByRole("link", { name: "View" });
    expect(viewLinks[0]).toHaveAttribute(
      "href",
      `/admin/monitoring/${MONITORING_SESSION_ID}?exam_session_id=${EXAM_SESSION_ID}`
    );
    expect(viewLinks[1]).toHaveAttribute(
      "href",
      `/admin/monitoring/mon00002-bbbb?exam_session_id=${EXAM_SESSION_ID}`
    );
  });

  it("paginates monitoring sessions for the selected exam session", async () => {
    const sessions: MonitoringSession[] = Array.from(
      { length: 11 },
      (_, index) =>
        makeMonitoringSession({
          id: `mon${String(index + 1).padStart(5, "0")}-aaaa`,
        })
    );
    const fetchMock = baseFetch((url) => {
      if (url.includes("offset=10")) {
        return jsonResponse(page([sessions[10]], 11, 10, 10));
      }
      if (url.includes("/exam-session-1/monitoring-sessions")) {
        return jsonResponse(page(sessions.slice(0, 10), 11, 10, 0));
      }
      throw new Error(`Unexpected monitoring request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    renderWithQuery(
      <MonitoringOverview initialExamSessionId={EXAM_SESSION_ID} />
    );

    expect(await screen.findByText("mon00001…")).toBeInTheDocument();
    expect(screen.getByText("Page 1 of 2")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Next page" }));
    expect(await screen.findByText("mon00011…")).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(([input]) =>
        String(input).includes("offset=10")
      )
    ).toBe(true);
  });

  it("shows loading, empty, and permission error states", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise<Response>(() => {}))
    );
    const loading = renderWithQuery(
      <MonitoringOverview initialExamSessionId={EXAM_SESSION_ID} />
    );
    expect(screen.getByText("Loading…")).toBeInTheDocument();
    loading.unmount();

    vi.stubGlobal(
      "fetch",
      baseFetch((url) => {
        if (url.includes("/exam-session-1/monitoring-sessions")) {
          return jsonResponse(page([], 0));
        }
        throw new Error(`Unexpected monitoring request: ${url}`);
      })
    );
    const empty = renderWithQuery(
      <MonitoringOverview initialExamSessionId={EXAM_SESSION_ID} />
    );
    expect(
      await screen.findByText("No monitoring sessions found")
    ).toBeInTheDocument();
    empty.unmount();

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
      <MonitoringOverview initialExamSessionId={EXAM_SESSION_ID} />
    );
    expect(
      (
        await screen.findAllByText(
          "You do not have permission to perform this action."
        )
      ).length
    ).toBeGreaterThan(0);
  });
});
