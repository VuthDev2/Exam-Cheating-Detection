import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ExamsManagement } from "@/features/exams/exams-management";
import { jsonResponse, renderWithQuery } from "@/test/query";
import type { Exam } from "@/types";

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
    status: index % 2 === 0 ? "published" : "draft",
    created_by: "admin-1",
    created_at: "2026-12-10T10:00:00Z",
    updated_at: "2026-12-10T10:00:00Z",
  };
}

const exams = Array.from({ length: 11 }, (_, index) => makeExam(index + 1));

function page(items: Exam[], total: number, limit = 10, offset = 0) {
  return { items, total, limit, offset };
}

describe("ExamsManagement", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("lists exams, distinguishes statuses, and paginates", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("offset=10")) {
        return jsonResponse(page([exams[10]], 11, 10, 10));
      }
      return jsonResponse(page(exams.slice(0, 10), 11, 10, 0));
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    renderWithQuery(<ExamsManagement />);

    expect(await screen.findByText("Exam 1")).toBeInTheDocument();
    expect(screen.getByText("Exam 10")).toBeInTheDocument();
    expect(screen.queryByText("Exam 11")).not.toBeInTheDocument();
    expect(screen.getAllByText("Draft").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Published").length).toBeGreaterThan(0);

    const firstView = screen.getAllByRole("link", { name: "View" })[0];
    expect(firstView).toHaveAttribute("href", "/admin/exams/exam-1");
    expect(screen.getByText("Page 1 of 2")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Next page" }));
    expect(await screen.findByText("Exam 11")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("filters exams by status", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      void input;
      return jsonResponse(page([], 0));
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    renderWithQuery(<ExamsManagement />);
    expect(await screen.findByText("No exams found")).toBeInTheDocument();

    await user.click(screen.getByRole("combobox", { name: "Filter by status" }));
    await user.click(screen.getByRole("option", { name: "Published" }));

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([input]) =>
          String(input).includes("status=published")
        )
      ).toBe(true);
    });
  });

  it("validates and submits the create-exam form", async () => {
    let createdBody: unknown = null;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/exams") && init?.method === "POST") {
          createdBody = JSON.parse(String(init.body));
          return jsonResponse(
            { ...makeExam(1), ...(createdBody as object) },
            201
          );
        }
        return jsonResponse(page([], 0));
      })
    );
    const user = userEvent.setup();

    renderWithQuery(<ExamsManagement />);
    await screen.findByText("No exams found");

    await user.click(screen.getByRole("button", { name: /create exam/i }));
    const dialog = await screen.findByRole("dialog");
    await user.click(
      within(dialog).getByRole("button", { name: "Create exam" })
    );
    expect(await within(dialog).findByText("Title is required.")).toBeInTheDocument();

    await user.type(within(dialog).getByLabelText("Title"), "New Exam");
    await user.type(within(dialog).getByLabelText("Description"), "Details");
    await user.click(
      within(dialog).getByRole("button", { name: "Create exam" })
    );

    await waitFor(() => {
      expect(createdBody).toEqual({
        title: "New Exam",
        description: "Details",
        scheduled_start: null,
        scheduled_end: null,
        duration_minutes: 60,
        status: "draft",
      });
    });
  });

  it("shows loading, empty, and permission error states", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise<Response>(() => {}))
    );
    const loading = renderWithQuery(<ExamsManagement />);
    expect(screen.getByText("Loading…")).toBeInTheDocument();
    loading.unmount();

    vi.stubGlobal("fetch", vi.fn(async () => jsonResponse(page([], 0))));
    const empty = renderWithQuery(<ExamsManagement />);
    expect(await screen.findByText("No exams found")).toBeInTheDocument();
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
    renderWithQuery(<ExamsManagement />);
    expect(
      await screen.findByText(
        "You do not have permission to perform this action."
      )
    ).toBeInTheDocument();
  });
});
