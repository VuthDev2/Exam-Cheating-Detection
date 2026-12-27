import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionsManagement } from "@/features/exam-sessions/sessions-management";
import { jsonResponse, renderWithQuery } from "@/test/query";
import type { Exam, ExamSession } from "@/types";

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

function makeExam(index: number): Exam {
  return {
    id: `exam-${index}`,
    title: `Exam ${index}`,
    description: null,
    scheduled_start: null,
    scheduled_end: null,
    duration_minutes: 60,
    status: "published",
    created_by: "admin-1",
    created_at: "2026-12-10T10:00:00Z",
    updated_at: "2026-12-10T10:00:00Z",
  };
}

function makeSession(index: number): ExamSession {
  return {
    id: `sess${index}-12345678`,
    exam_id: "exam-1",
    scheduled_start: "2026-12-20T09:00:00Z",
    scheduled_end: "2026-12-20T10:00:00Z",
    status: index % 2 === 0 ? "running" : "scheduled",
    started_at: null,
    ended_at: null,
    created_at: "2026-12-10T10:00:00Z",
    updated_at: "2026-12-10T10:00:00Z",
  };
}

const sessions = Array.from({ length: 11 }, (_, index) =>
  makeSession(index + 1)
);

function page<T>(items: T[], total: number, limit = 10, offset = 0) {
  return { items, total, limit, offset };
}

describe("SessionsManagement", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("lists sessions with exam titles and paginates", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/exams")) {
        return jsonResponse(page([makeExam(1)], 1, 100, 0));
      }
      if (url.includes("offset=10")) {
        return jsonResponse(page([sessions[10]], 11, 10, 10));
      }
      return jsonResponse(page(sessions.slice(0, 10), 11, 10, 0));
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    renderWithQuery(<SessionsManagement />);

    expect(await screen.findByText("sess1-12…")).toBeInTheDocument();
    expect(screen.getAllByText("Exam 1").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Scheduled").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Running").length).toBeGreaterThan(0);
    expect(screen.getByText("Page 1 of 2")).toBeInTheDocument();

    const viewLink = screen.getAllByRole("link", { name: "View" })[0];
    expect(viewLink).toHaveAttribute(
      "href",
      "/admin/exam-sessions/sess1-12345678"
    );

    await user.click(screen.getByRole("button", { name: "Next page" }));
    expect(await screen.findByText("sess11-1…")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalled();
  });

  it("applies exam and status filters", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/exams")) {
        return jsonResponse(page([makeExam(1)], 1, 100, 0));
      }
      return jsonResponse(page([], 0));
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    renderWithQuery(<SessionsManagement />);
    expect(await screen.findByText("No exam sessions found")).toBeInTheDocument();

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([input]) =>
          String(input).includes("/exams?limit=100")
        )
      ).toBe(true);
    });

    await user.click(screen.getByRole("combobox", { name: "Filter by exam" }));
    await user.click(screen.getByRole("option", { name: "Exam 1" }));
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([input]) =>
          String(input).includes("exam_id=exam-1")
        )
      ).toBe(true);
    });

    await user.click(
      screen.getByRole("combobox", { name: "Filter by status" })
    );
    await user.click(screen.getByRole("option", { name: "Running" }));
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([input]) => {
          const url = String(input);
          return url.includes("exam_id=exam-1") && url.includes("status=running");
        })
      ).toBe(true);
    });
  });

  it("validates and submits the create-session form", async () => {
    let createdBody: unknown = null;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.includes("/exams")) {
          return jsonResponse(page([makeExam(1)], 1, 100, 0));
        }
        if (url.endsWith("/exam-sessions") && init?.method === "POST") {
          createdBody = JSON.parse(String(init.body));
          return jsonResponse(makeSession(1), 201);
        }
        return jsonResponse(page([], 0));
      })
    );
    const user = userEvent.setup();

    renderWithQuery(<SessionsManagement />);
    await screen.findByText("No exam sessions found");

    await user.click(screen.getByRole("button", { name: /create session/i }));
    const dialog = await screen.findByRole("dialog");

    await user.click(
      within(dialog).getByRole("button", { name: "Create session" })
    );
    expect(await within(dialog).findByText("Exam is required.")).toBeInTheDocument();
    expect(within(dialog).getByText("Start time is required.")).toBeInTheDocument();
    expect(within(dialog).getByText("End time is required.")).toBeInTheDocument();

    await user.click(within(dialog).getByRole("combobox", { name: "Exam" }));
    await user.click(screen.getByRole("option", { name: "Exam 1" }));
    await user.type(
      within(dialog).getByLabelText("Scheduled start"),
      "2026-12-20T09:00"
    );
    await user.type(
      within(dialog).getByLabelText("Scheduled end"),
      "2026-12-20T10:00"
    );
    await user.click(
      within(dialog).getByRole("button", { name: "Create session" })
    );

    await waitFor(() => {
      expect(createdBody).toEqual({
        exam_id: "exam-1",
        scheduled_start: new Date("2026-12-20T09:00").toISOString(),
        scheduled_end: new Date("2026-12-20T10:00").toISOString(),
      });
    });
  });

  it("offers only published exams when creating a session", async () => {
    const draft = makeExam(2);
    draft.status = "draft";
    draft.title = "Draft Exam";
    const archived = makeExam(3);
    archived.status = "archived";
    archived.title = "Archived Exam";
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/exams")) {
          return jsonResponse(page([makeExam(1), draft, archived], 3, 100, 0));
        }
        return jsonResponse(page([], 0));
      })
    );
    const user = userEvent.setup();

    renderWithQuery(<SessionsManagement />);
    await screen.findByText("No exam sessions found");

    await user.click(screen.getByRole("button", { name: /create session/i }));
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("combobox", { name: "Exam" }));

    expect(
      screen.getByRole("option", { name: "Exam 1" })
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("option", { name: "Draft Exam" })
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("option", { name: "Archived Exam" })
    ).not.toBeInTheDocument();
  });

  it("shows guidance when no published exam is available", async () => {
    const draft = makeExam(2);
    draft.status = "draft";
    draft.title = "Draft Exam";
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/exams")) {
          return jsonResponse(page([draft], 1, 100, 0));
        }
        return jsonResponse(page([], 0));
      })
    );
    const user = userEvent.setup();

    renderWithQuery(<SessionsManagement />);
    await screen.findByText("No exam sessions found");

    await user.click(screen.getByRole("button", { name: /create session/i }));
    const dialog = await screen.findByRole("dialog");
    expect(
      await within(dialog).findByText(/No published exams are available/i)
    ).toBeInTheDocument();
    expect(
      within(dialog).getByRole("link", {
        name: "Open exams to publish a draft",
      })
    ).toHaveAttribute("href", "/admin/exams");
  });

  it("shows loading, empty, and permission error states", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise<Response>(() => {}))
    );
    const loading = renderWithQuery(<SessionsManagement />);
    expect(screen.getByText("Loading…")).toBeInTheDocument();
    loading.unmount();

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        void input;
        return jsonResponse(page([], 0));
      })
    );
    const empty = renderWithQuery(<SessionsManagement />);
    expect(await screen.findByText("No exam sessions found")).toBeInTheDocument();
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
    renderWithQuery(<SessionsManagement />);
    expect(
      await screen.findByText(
        "You do not have permission to perform this action."
      )
    ).toBeInTheDocument();
  });
});
