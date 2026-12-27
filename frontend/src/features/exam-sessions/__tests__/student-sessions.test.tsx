import { afterEach, describe, expect, it, vi } from "vitest";
import userEvent from "@testing-library/user-event";
import { screen, waitFor, within } from "@testing-library/react";
import { StudentSessions } from "@/features/exam-sessions/student-sessions";
import { jsonResponse, renderWithQuery } from "@/test/query";
import { makeContext, makeSession } from "@/test/student-fixtures";

function setupFetch(sessions = defaultSessions()) {
  return vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith("/me/exam-sessions")) {
      return jsonResponse(sessions);
    }
    if (url.includes("/exam-sessions/") && url.endsWith("/student-context")) {
      const id = url.split("/exam-sessions/")[1].split("/student-context")[0];
      const titles: Record<string, string> = {
        "session-1": "Data Structures Final",
        "session-2": "Algorithms Midterm",
        "session-3": "Operating Systems Final",
      };
      const session = sessions.find((item) => item.id === id);
      return jsonResponse(
        makeContext(id, {
          title: titles[id] ?? "Exam",
          sessionStatus: session?.status ?? "scheduled",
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
      status: "finished",
      scheduled_start: "2026-12-18T09:00:00Z",
      scheduled_end: "2026-12-18T10:00:00Z",
      ended_at: "2026-12-18T10:00:00Z",
    }),
    makeSession({
      id: "session-1",
      status: "running",
      scheduled_start: "2026-12-20T09:00:00Z",
      scheduled_end: "2026-12-20T10:00:00Z",
    }),
    makeSession({
      id: "session-2",
      status: "scheduled",
      scheduled_start: "2026-12-28T09:00:00Z",
      scheduled_end: "2026-12-28T10:00:00Z",
      started_at: null,
    }),
  ];
}

describe("StudentSessions (My exams)", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows accurate filter counts and exam titles", async () => {
    vi.stubGlobal("fetch", setupFetch());
    renderWithQuery(<StudentSessions />);

    expect(
      await screen.findByRole("heading", { name: "Data Structures Final" })
    ).toBeInTheDocument();
    const filters = screen.getByRole("group", {
      name: /filter sessions by status/i,
    });
    expect(
      within(filters).getByRole("button", { name: /All/ })
    ).toHaveTextContent("3");
    expect(
      within(filters).getByRole("button", { name: /Running/ })
    ).toHaveTextContent("1");
    expect(
      within(filters).getByRole("button", { name: /Scheduled/ })
    ).toHaveTextContent("1");
    expect(
      within(filters).getByRole("button", { name: /Finished/ })
    ).toHaveTextContent("1");
    expect(
      within(filters).getByRole("button", { name: /Cancelled/ })
    ).toHaveTextContent("0");

    // Running sessions are listed first.
    const headings = screen.getAllByRole("heading", { level: 3 });
    expect(headings[0]).toHaveTextContent("Data Structures Final");
  });

  it("filters sessions by status and resets from an empty filter", async () => {
    vi.stubGlobal("fetch", setupFetch());
    const user = userEvent.setup();
    renderWithQuery(<StudentSessions />);

    await screen.findByRole("heading", { name: "Data Structures Final" });
    const filters = screen.getByRole("group", {
      name: /filter sessions by status/i,
    });

    await user.click(within(filters).getByRole("button", { name: /Finished/ }));
    expect(
      screen.getByRole("heading", { name: "Operating Systems Final" })
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "Data Structures Final" })
    ).not.toBeInTheDocument();

    await user.click(
      within(filters).getByRole("button", { name: /Cancelled/ })
    );
    expect(screen.getByText("No sessions in this view")).toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: "Show all sessions" })
    );
    expect(
      await screen.findByRole("heading", { name: "Data Structures Final" })
    ).toBeInTheDocument();
  });

  it("shows an empty state when no sessions are assigned", async () => {
    vi.stubGlobal("fetch", setupFetch([]));
    renderWithQuery(<StudentSessions />);

    expect(
      await screen.findByText("No exams assigned yet")
    ).toBeInTheDocument();
  });

  it("shows an error state when the session list fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse(
          { error: { code: "server_error", message: "Server unavailable." } },
          500
        )
      )
    );
    renderWithQuery(<StudentSessions />);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeInTheDocument();
    });
    expect(
      screen.getByRole("button", { name: /Try again/i })
    ).toBeInTheDocument();
  });
});
