import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ExamDetail } from "@/features/exams/exam-detail";
import { jsonResponse, renderWithQuery } from "@/test/query";
import type { Exam } from "@/types";

const { pushMock } = vi.hoisted(() => ({ pushMock: vi.fn() }));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock, replace: vi.fn() }),
}));

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

function initialExam(status: Exam["status"] = "draft"): Exam {
  return {
    id: "exam-1",
    title: "Algebra Midterm",
    description: "Chapter 1 to 4",
    scheduled_start: "2026-12-20T09:00:00Z",
    scheduled_end: "2026-12-20T10:00:00Z",
    duration_minutes: 60,
    status,
    created_by: "admin-1",
    created_at: "2026-12-10T10:00:00Z",
    updated_at: "2026-12-10T10:00:00Z",
  };
}

describe("ExamDetail", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    pushMock.mockReset();
  });

  it("shows exam details, edits, and publishes a draft", async () => {
    let current = initialExam();
    const patchBodies: unknown[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/exams/exam-1") && init?.method === "PATCH") {
          const body = JSON.parse(String(init.body));
          patchBodies.push(body);
          current = { ...current, ...body, updated_at: "2026-12-11T10:00:00Z" };
          return jsonResponse(current);
        }
        return jsonResponse(current);
      })
    );
    const user = userEvent.setup();

    renderWithQuery(<ExamDetail examId="exam-1" />);

    expect(await screen.findByText("Algebra Midterm")).toBeInTheDocument();
    expect(screen.getByText("Chapter 1 to 4")).toBeInTheDocument();
    expect(screen.getAllByText("Draft").length).toBeGreaterThan(0);
    expect(screen.getAllByText("60 minutes").length).toBeGreaterThan(0);
    expect(screen.getByText("admin-1")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Edit" }));
    const dialog = await screen.findByRole("dialog");
    const titleInput = within(dialog).getByLabelText("Title");
    await user.clear(titleInput);
    await user.type(titleInput, "Updated Midterm");
    await user.click(
      within(dialog).getByRole("button", { name: "Save changes" })
    );

    await waitFor(() => {
      expect(patchBodies.length).toBe(1);
      expect((patchBodies[0] as { title: string }).title).toBe(
        "Updated Midterm"
      );
    });
    expect(await screen.findByText("Updated Midterm")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Publish" }));
    const publishDialog = await screen.findByRole("dialog");
    expect(within(publishDialog).getByText("Publish exam")).toBeInTheDocument();
    await user.click(
      within(publishDialog).getByRole("button", { name: "Publish" })
    );

    await waitFor(() => {
      expect(patchBodies).toContainEqual({ status: "published" });
    });
    expect(await screen.findByRole("button", { name: "Archive" })).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Publish" })
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Edit" })
    ).not.toBeInTheDocument();
  });

  it("confirms archive and makes the archived exam read-only", async () => {
    let current = initialExam("published");
    let archiveBody: unknown = null;
    let deleteCalled = false;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/exams/exam-1") && init?.method === "PATCH") {
          archiveBody = JSON.parse(String(init.body));
          current = {
            ...current,
            ...(archiveBody as Partial<Exam>),
          };
          return jsonResponse(current);
        }
        if (url.endsWith("/exams/exam-1") && init?.method === "DELETE") {
          deleteCalled = true;
          return new Response(null, { status: 204 });
        }
        return jsonResponse(current);
      })
    );
    const user = userEvent.setup();

    renderWithQuery(<ExamDetail examId="exam-1" />);
    await screen.findByText("Algebra Midterm");

    await user.click(screen.getByRole("button", { name: "Archive" }));
    const archiveDialog = await screen.findByRole("dialog");
    expect(within(archiveDialog).getByText("Archive exam")).toBeInTheDocument();
    await user.click(
      within(archiveDialog).getByRole("button", { name: "Archive" })
    );

    await waitFor(() => {
      expect(archiveBody).toEqual({ status: "archived" });
    });
    expect(
      screen.queryByRole("button", { name: "Edit" })
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Publish" })
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Archive" })
    ).not.toBeInTheDocument();
    expect(
      await screen.findByText(/archived and read-only/i)
    ).toBeInTheDocument();
    const deleteButton = screen.getByRole("button", { name: "Delete" });
    expect(deleteButton).toBeDisabled();
    expect(deleteCalled).toBe(false);
  });

  it("deletes a draft exam after confirmation", async () => {
    const current = initialExam("draft");
    let deleteCalled = false;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/exams/exam-1") && init?.method === "DELETE") {
          deleteCalled = true;
          return new Response(null, { status: 204 });
        }
        return jsonResponse(current);
      })
    );
    const user = userEvent.setup();

    renderWithQuery(<ExamDetail examId="exam-1" />);
    await screen.findByText("Algebra Midterm");

    await user.click(screen.getByRole("button", { name: "Delete" }));
    const deleteDialog = await screen.findByRole("dialog");
    expect(within(deleteDialog).getByText("Delete exam")).toBeInTheDocument();
    await user.click(
      within(deleteDialog).getByRole("button", { name: "Delete" })
    );

    await waitFor(() => {
      expect(deleteCalled).toBe(true);
      expect(pushMock).toHaveBeenCalledWith("/admin/exams");
    });
  });

  it("shows backend validation errors for invalid actions", async () => {
    const current = initialExam("draft");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/exams/exam-1") && init?.method === "PATCH") {
          return jsonResponse(
            {
              error: {
                code: "bad_request",
                message: "Exam title is required before publishing.",
              },
            },
            400
          );
        }
        return jsonResponse(current);
      })
    );
    const user = userEvent.setup();

    renderWithQuery(<ExamDetail examId="exam-1" />);
    await screen.findByText("Algebra Midterm");

    await user.click(screen.getByRole("button", { name: "Publish" }));
    const dialog = await screen.findByRole("dialog");
    await user.click(
      within(dialog).getByRole("button", { name: "Publish" })
    );

    expect(
      await screen.findByText("Exam title is required before publishing.")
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
    renderWithQuery(<ExamDetail examId="exam-1" />);

    expect(
      await screen.findByText(
        "You do not have permission to perform this action."
      )
    ).toBeInTheDocument();
  });
});
