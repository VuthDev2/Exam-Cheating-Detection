import { afterEach, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ExamQuestions } from "@/features/exams/exam-questions";
import { jsonResponse, renderWithQuery } from "@/test/query";
import type { Exam } from "@/types";

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

const draftExam: Exam = {
  id: "exam-1",
  title: "Algebra Midterm",
  description: "Chapter 1 to 4",
  scheduled_start: "2026-12-20T09:00:00Z",
  scheduled_end: "2026-12-20T10:00:00Z",
  duration_minutes: 60,
  status: "draft",
  created_by: "admin-1",
  created_at: "2026-12-10T10:00:00Z",
  updated_at: "2026-12-10T10:00:00Z",
};

describe("ExamQuestions upload", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("posts CSV content to the import endpoint", async () => {
    const importBodies: unknown[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/exams/exam-1/questions/import")) {
          importBodies.push(JSON.parse(String(init?.body)));
          return jsonResponse(
            { imported: 1, questions: [] },
            201
          );
        }
        return jsonResponse([]);
      })
    );
    const user = userEvent.setup();
    renderWithQuery(<ExamQuestions exam={draftExam} />);

    await user.click(
      await screen.findByRole("button", { name: "Upload questions" })
    );
    const dialog = await screen.findByRole("dialog");
    const csv =
      "question_type,prompt,marks,options,correct_answers\n" +
      "multiple_choice,What is 2 + 2?,1,3|4|5,2";
    await user.type(
      screen.getByLabelText("Questions CSV or JSON"),
      csv
    );
    await user.click(
      screen.getByRole("button", { name: "Import questions" })
    );

    expect(importBodies).toEqual([{ content: csv }]);
    expect(dialog).toBeTruthy();
  });

  it("shows row errors when the backend rejects the file", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/exams/exam-1/questions/import")) {
          return jsonResponse(
            {
              error: {
                code: "invalid_import",
                message: "Question import failed.",
                details: [
                  { row: 2, message: "Correct option 3 is out of range (1-2)." },
                ],
              },
            },
            400
          );
        }
        return jsonResponse([]);
      })
    );
    const user = userEvent.setup();
    renderWithQuery(<ExamQuestions exam={draftExam} />);

    await user.click(
      await screen.findByRole("button", { name: "Upload questions" })
    );
    await user.type(
      screen.getByLabelText("Questions CSV or JSON"),
      "question_type,prompt,marks,options,correct_answers"
    );
    await user.click(
      screen.getByRole("button", { name: "Import questions" })
    );

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(
      "Row 2: Correct option 3 is out of range (1-2)."
    );
  });
});
