import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  QuestionBankManagement,
  normalizeOptionsForType,
} from "@/features/question-bank/question-bank-management";
import { jsonResponse, renderWithQuery } from "@/test/query";
import type { QuestionBankItem } from "@/types";

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

function makeItem(overrides: Partial<QuestionBankItem> = {}): QuestionBankItem {
  return {
    id: "bank-1",
    question_type: "multiple_choice",
    prompt: "2 + 2?",
    marks: 2,
    options: [
      { text: "4", is_correct: true },
      { text: "5", is_correct: false },
    ],
    accepted_text_answers: [],
    requires_manual_grading: false,
    created_at: "2026-12-31T10:00:00Z",
    updated_at: "2026-12-31T10:00:00Z",
    ...overrides,
  };
}

describe("normalizeOptionsForType", () => {
  it("keeps exactly two options with one correct answer for true/false", () => {
    const result = normalizeOptionsForType("true_false", [
      { text: "Yes", is_correct: true },
      { text: "No", is_correct: true },
      { text: "Maybe", is_correct: false },
    ]);
    expect(result).toHaveLength(2);
    expect(result.map((option) => option.is_correct)).toEqual([true, false]);
  });

  it("keeps exactly one correct option for multiple choice", () => {
    const result = normalizeOptionsForType("multiple_choice", [
      { text: "A", is_correct: false },
      { text: "B", is_correct: false },
    ]);
    expect(result.map((option) => option.is_correct)).toEqual([true, false]);
  });

  it("does not change multiple-select options", () => {
    const options = [
      { text: "A", is_correct: true },
      { text: "B", is_correct: true },
      { text: "C", is_correct: false },
    ];
    expect(normalizeOptionsForType("multiple_select", options)).toBe(options);
  });
});

describe("QuestionBankManagement", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("lists bank questions and creates a new one", async () => {
    const createdCalls: unknown[] = [];
    let items = [makeItem()];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = (init?.method ?? "GET").toUpperCase();
        if (url.endsWith("/question-bank") && method === "POST") {
          const body = JSON.parse(String(init?.body ?? "{}"));
          createdCalls.push(body);
          const created = makeItem({
            id: "bank-2",
            prompt: body.prompt,
            marks: body.marks,
            options: body.options,
          });
          items = [...items, created];
          return jsonResponse(created);
        }
        return jsonResponse(items);
      })
    );
    const user = userEvent.setup();

    renderWithQuery(<QuestionBankManagement />);

    expect(await screen.findByText("2 + 2?")).toBeInTheDocument();
    expect(screen.getByText("1 question in the bank.")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Add question/i }));
    const dialog = await screen.findByRole("dialog");
    await user.type(within(dialog).getByLabelText("Prompt"), "3 + 3?");
    await user.clear(within(dialog).getByLabelText("Marks"));
    await user.type(within(dialog).getByLabelText("Marks"), "3");
    await user.type(within(dialog).getByLabelText("Option 1"), "6");
    await user.type(within(dialog).getByLabelText("Option 2"), "7");
    await user.click(
      within(dialog).getByRole("button", { name: "Save question" })
    );

    await waitFor(() => {
      expect(createdCalls).toHaveLength(1);
    });
    expect(createdCalls[0]).toMatchObject({
      question_type: "multiple_choice",
      prompt: "3 + 3?",
      marks: 3,
      options: [
        { text: "6", is_correct: true },
        { text: "7", is_correct: false },
      ],
      accepted_text_answers: [],
      requires_manual_grading: false,
    });
  });

  it("deletes a bank question after confirmation", async () => {
    const deletedUrls: string[] = [];
    let items = [makeItem()];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = (init?.method ?? "GET").toUpperCase();
        if (method === "DELETE") {
          deletedUrls.push(url);
          items = [];
          return jsonResponse(null, 204);
        }
        return jsonResponse(items);
      })
    );
    const user = userEvent.setup();

    renderWithQuery(<QuestionBankManagement />);

    await screen.findByText("2 + 2?");
    await user.click(
      screen.getByRole("button", { name: "Delete question 2 + 2?" })
    );
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Delete" }));

    await waitFor(() => {
      expect(deletedUrls).toHaveLength(1);
    });
    expect(deletedUrls[0]).toContain("/question-bank/bank-1");
  });
});
