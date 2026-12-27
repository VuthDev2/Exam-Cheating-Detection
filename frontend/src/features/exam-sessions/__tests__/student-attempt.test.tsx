import { afterEach, describe, expect, it, vi } from "vitest";
import userEvent from "@testing-library/user-event";
import { screen, waitFor } from "@testing-library/react";
import { StudentExamAttempt } from "@/features/exam-sessions/student-attempt";
import { jsonResponse, renderWithQuery } from "@/test/query";
import { makeContext } from "@/test/student-fixtures";
import type { ExamAttempt, StudentExamQuestion } from "@/types";

function makeAttempt(overrides: Partial<ExamAttempt> = {}): ExamAttempt {
  return {
    id: "attempt-1",
    exam_session_id: "session-1",
    participant_id: "participant-1",
    status: "in_progress",
    started_at: "2026-12-20T09:00:00Z",
    deadline: "2026-12-20T10:00:00Z",
    submitted_at: null,
    created_at: "2026-12-20T09:00:00Z",
    updated_at: "2026-12-20T09:00:00Z",
    ...overrides,
  };
}

const questions: StudentExamQuestion[] = [
  {
    id: "q-mc",
    question_type: "multiple_choice",
    prompt: "Pick one",
    marks: 2,
    position: 1,
    is_required: true,
    options: [
      { id: "opt-a", option_text: "Alpha", position: 1 },
      { id: "opt-b", option_text: "Beta", position: 2 },
    ],
  },
  {
    id: "q-ms",
    question_type: "multiple_select",
    prompt: "Pick many",
    marks: 3,
    position: 2,
    is_required: true,
    options: [
      { id: "ms-a", option_text: "One", position: 1 },
      { id: "ms-b", option_text: "Two", position: 2 },
    ],
  },
  {
    id: "q-text",
    question_type: "short_answer",
    prompt: "Write answer",
    marks: 1,
    position: 3,
    is_required: true,
    options: [],
  },
];

function eligibleContext(overrides = {}) {
  return makeContext("session-1", {
    joinStatus: "joined",
    noticeAcknowledged: true,
    monitoringStatus: "monitoring",
    monitoringId: "monitoring-1",
    readiness: "active",
    canStartAttempt: true,
    ...overrides,
  });
}

function setupFetch(handlers: {
  context?: () => Response;
  attemptGet?: () => Response;
  attemptCreate?: () => Response;
  questions?: () => Response;
  answers?: () => Response;
  answerSave?: (body: Record<string, unknown>, questionId: string) => Response;
  attemptSubmit?: () => Response;
  receipt?: () => Response;
  requests?: Array<{
    method: string;
    url: string;
    body: Record<string, unknown> | null;
  }>;
}) {
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    const body =
      typeof init?.body === "string"
        ? (JSON.parse(init.body) as Record<string, unknown>)
        : null;
    handlers.requests?.push({ method, url, body });

    if (url.endsWith("/exam-sessions/session-1/student-context") && method === "GET") {
      return handlers.context?.() ?? jsonResponse(eligibleContext());
    }
    if (url.endsWith("/exam-sessions/session-1/attempt") && method === "GET") {
      return (
        handlers.attemptGet?.() ??
        jsonResponse(
          { error: { code: "not_found", message: "Attempt not found." } },
          404
        )
      );
    }
    if (url.endsWith("/exam-sessions/session-1/attempt") && method === "POST") {
      return handlers.attemptCreate?.() ?? jsonResponse(makeAttempt());
    }
    if (url.endsWith("/attempt/questions") && method === "GET") {
      return handlers.questions?.() ?? jsonResponse(questions);
    }
    if (url.endsWith("/attempt/answers") && method === "GET") {
      return handlers.answers?.() ?? jsonResponse([]);
    }
    if (url.includes("/attempt/answers/") && method === "PUT") {
      const questionId = url.split("/attempt/answers/")[1];
      return (
        handlers.answerSave?.(body ?? {}, questionId) ??
        jsonResponse({
          id: "answer-1",
          attempt_id: "attempt-1",
          question_id: questionId,
          selected_option_ids: body?.selected_option_ids ?? null,
          text_answer: body?.text_answer ?? null,
          saved_at: "2026-12-20T09:10:00Z",
          created_at: "2026-12-20T09:10:00Z",
          updated_at: "2026-12-20T09:10:00Z",
        })
      );
    }
    if (url.endsWith("/attempt/submit") && method === "POST") {
      return (
        handlers.attemptSubmit?.() ??
        jsonResponse(
          makeAttempt({
            status: "submitted",
            submitted_at: "2026-12-20T09:30:00Z",
          })
        )
      );
    }
    if (url.endsWith("/attempt/receipt") && method === "GET") {
      return (
        handlers.receipt?.() ??
        jsonResponse({
          exam_title: "Data Structures Final",
          status: "submitted",
          submitted_at: "2026-12-20T09:30:00Z",
          answered_count: 1,
          unanswered_count: 2,
          total_questions: 3,
        })
      );
    }
    throw new Error(`Unexpected request: ${method} ${url}`);
  });
}

describe("StudentExamAttempt", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.clearAllMocks();
    window.localStorage.clear();
  });

  it("renders the exam title as the page level-one heading", async () => {
    vi.stubGlobal(
      "fetch",
      setupFetch({ attemptGet: () => jsonResponse(makeAttempt()) })
    );
    renderWithQuery(<StudentExamAttempt sessionId="session-1" />);

    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "Data Structures Final",
      })
    ).toBeInTheDocument();
  });

  it("shows a pre-start state and loads questions only after start", async () => {
    const requests: Array<{
      method: string;
      url: string;
      body: Record<string, unknown> | null;
    }> = [];
    vi.stubGlobal("fetch", setupFetch({ requests }));
    const user = userEvent.setup();
    renderWithQuery(<StudentExamAttempt sessionId="session-1" />);

    const start = await screen.findByRole("button", { name: "Start exam" });
    expect(
      screen.queryByText(/Attempt not found/i)
    ).not.toBeInTheDocument();
    // Questions are not requested before a valid attempt exists.
    expect(
      requests.some((request) => request.url.endsWith("/attempt/questions"))
    ).toBe(false);

    await user.click(start);

    expect(
      await screen.findByText(/Pick one/)
    ).toBeInTheDocument();
    expect(
      requests.some(
        (request) =>
          request.method === "POST" &&
          request.url.endsWith("/exam-sessions/session-1/attempt")
      )
    ).toBe(true);
    expect(
      requests.some((request) => request.url.endsWith("/attempt/questions"))
    ).toBe(true);
  });

  it("does not show Start exam when the backend denies eligibility", async () => {
    const requests: Array<{
      method: string;
      url: string;
      body: Record<string, unknown> | null;
    }> = [];
    vi.stubGlobal(
      "fetch",
      setupFetch({
        requests,
        context: () =>
          jsonResponse(
            eligibleContext({
              canStartAttempt: false,
              joinStatus: "invited",
              noticeAcknowledged: false,
              monitoringStatus: null,
            })
          ),
      })
    );
    renderWithQuery(<StudentExamAttempt sessionId="session-1" />);

    expect(
      await screen.findByText(/Join the exam session/i)
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Start exam" })
    ).not.toBeInTheDocument();
    expect(
      requests.some((request) => request.url.endsWith("/attempt/questions"))
    ).toBe(false);
  });

  it("restores an existing attempt without creating a duplicate", async () => {
    const requests: Array<{
      method: string;
      url: string;
      body: Record<string, unknown> | null;
    }> = [];
    vi.stubGlobal(
      "fetch",
      setupFetch({
        requests,
        attemptGet: () => jsonResponse(makeAttempt()),
        answers: () =>
          jsonResponse([
            {
              id: "answer-1",
              attempt_id: "attempt-1",
              question_id: "q-mc",
              selected_option_ids: ["opt-b"],
              text_answer: null,
              saved_at: "2026-12-20T09:05:00Z",
              created_at: "2026-12-20T09:05:00Z",
              updated_at: "2026-12-20T09:05:00Z",
            },
          ]),
      })
    );
    renderWithQuery(<StudentExamAttempt sessionId="session-1" />);

    expect(await screen.findByText(/Pick one/)).toBeInTheDocument();
    const option = screen.getByRole("radio", { name: /Beta/ });
    await waitFor(() => expect(option).toBeChecked());
    expect(
      requests.some(
        (request) =>
          request.method === "POST" &&
          request.url.endsWith("/exam-sessions/session-1/attempt")
      )
    ).toBe(false);
  });

  it("shows a start error when the create request fails", async () => {
    vi.stubGlobal(
      "fetch",
      setupFetch({
        attemptCreate: () =>
          jsonResponse(
            {
              error: {
                code: "monitoring_not_active",
                message: "Monitoring must be active.",
              },
            },
            409
          ),
      })
    );
    const user = userEvent.setup();
    renderWithQuery(<StudentExamAttempt sessionId="session-1" />);

    await user.click(await screen.findByRole("button", { name: "Start exam" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /Start camera monitoring/i
    );
    expect(
      screen.getByRole("button", { name: "Start exam" })
    ).toBeInTheDocument();
  });

  it("shows an error state for non-404 attempt lookup failures", async () => {
    vi.stubGlobal(
      "fetch",
      setupFetch({
        attemptGet: () =>
          jsonResponse(
            { error: { code: "forbidden", message: "Insufficient permissions." } },
            403
          ),
      })
    );
    renderWithQuery(<StudentExamAttempt sessionId="session-1" />);

    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Start exam" })
    ).not.toBeInTheDocument();
  });

  it("saves the first selected option and the latest changed answer", async () => {
    const saved: Array<{ questionId: string; body: Record<string, unknown> }> = [];
    vi.stubGlobal(
      "fetch",
      setupFetch({
        attemptGet: () => jsonResponse(makeAttempt()),
        answerSave: (body, questionId) => {
          saved.push({ questionId, body });
          return jsonResponse({
            id: "answer-1",
            attempt_id: "attempt-1",
            question_id: questionId,
            selected_option_ids: body.selected_option_ids ?? null,
            text_answer: body.text_answer ?? null,
            saved_at: "2026-12-20T09:10:00Z",
            created_at: "2026-12-20T09:10:00Z",
            updated_at: "2026-12-20T09:10:00Z",
          });
        },
      })
    );
    const user = userEvent.setup();
    renderWithQuery(<StudentExamAttempt sessionId="session-1" />);

    const alpha = await screen.findByRole("radio", { name: /Alpha/ });
    await user.click(alpha);
    await waitFor(() => {
      expect(saved).toHaveLength(1);
    });
    expect(saved[0].questionId).toBe("q-mc");
    expect(saved[0].body.selected_option_ids).toEqual(["opt-a"]);

    const beta = screen.getByRole("radio", { name: /Beta/ });
    await user.click(beta);
    await waitFor(() => {
      expect(saved).toHaveLength(2);
    });
    expect(saved[1].body.selected_option_ids).toEqual(["opt-b"]);
  });

  it("handles multiple-select updates", async () => {
    const savedBodies: Array<Record<string, unknown>> = [];
    vi.stubGlobal(
      "fetch",
      setupFetch({
        attemptGet: () => jsonResponse(makeAttempt()),
        answerSave: (body, questionId) => {
          if (questionId === "q-ms") savedBodies.push(body);
          return jsonResponse({
            id: "answer-2",
            attempt_id: "attempt-1",
            question_id: questionId,
            selected_option_ids: body.selected_option_ids ?? null,
            text_answer: body.text_answer ?? null,
            saved_at: "2026-12-20T09:10:00Z",
            created_at: "2026-12-20T09:10:00Z",
            updated_at: "2026-12-20T09:10:00Z",
          });
        },
      })
    );
    const user = userEvent.setup();
    renderWithQuery(<StudentExamAttempt sessionId="session-1" />);

    const one = await screen.findByRole("checkbox", { name: /One/ });
    const two = screen.getByRole("checkbox", { name: /Two/ });
    await user.click(one);
    await waitFor(() => expect(savedBodies).toHaveLength(1));
    expect(savedBodies[0].selected_option_ids).toEqual(["ms-a"]);

    await user.click(two);
    await waitFor(() => expect(savedBodies).toHaveLength(2));
    expect(savedBodies[1].selected_option_ids).toEqual(["ms-a", "ms-b"]);

    await user.click(one);
    await waitFor(() => expect(savedBodies).toHaveLength(3));
    expect(savedBodies[2].selected_option_ids).toEqual(["ms-b"]);
  });

  it("debounces text autosave and saves the latest text", async () => {
    const saved: Array<Record<string, unknown>> = [];
    vi.stubGlobal(
      "fetch",
      setupFetch({
        attemptGet: () => jsonResponse(makeAttempt()),
        answerSave: (body, questionId) => {
          if (questionId === "q-text") saved.push(body);
          return jsonResponse({
            id: "answer-3",
            attempt_id: "attempt-1",
            question_id: questionId,
            selected_option_ids: null,
            text_answer: body.text_answer ?? null,
            saved_at: "2026-12-20T09:10:00Z",
            created_at: "2026-12-20T09:10:00Z",
            updated_at: "2026-12-20T09:10:00Z",
          });
        },
      })
    );
    const user = userEvent.setup();
    renderWithQuery(<StudentExamAttempt sessionId="session-1" />);

    const textarea = await screen.findByLabelText("Answer for question 3");
    await user.type(textarea, "hello");
    // Debounce means no save immediately.
    expect(saved).toHaveLength(0);
    await waitFor(() => expect(saved).toHaveLength(1), { timeout: 2000 });
    expect(saved[0].text_answer).toBe("hello");
  });

  it("does not run concurrent duplicate saves and keeps the latest value", async () => {
    const savedPayloads: Array<Record<string, unknown>> = [];
    const releaseFirst: { resolve: (() => void) | null } = { resolve: null };
    let inFlightForQuestion = 0;
    let maxInFlightForQuestion = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? "GET";
        const body =
          typeof init?.body === "string"
            ? (JSON.parse(init.body) as Record<string, unknown>)
            : {};
        if (url.endsWith("/student-context")) {
          return jsonResponse(eligibleContext());
        }
        if (url.endsWith("/attempt") && method === "GET") {
          return jsonResponse(makeAttempt());
        }
        if (url.endsWith("/questions")) return jsonResponse(questions);
        if (url.endsWith("/answers") && method === "GET") return jsonResponse([]);
        if (url.includes("/answers/q-mc") && method === "PUT") {
          inFlightForQuestion += 1;
          maxInFlightForQuestion = Math.max(
            maxInFlightForQuestion,
            inFlightForQuestion
          );
          savedPayloads.push(body);
          if (savedPayloads.length === 1) {
            await new Promise<void>((resolve) => {
              releaseFirst.resolve = resolve;
            });
          }
          inFlightForQuestion -= 1;
          return jsonResponse({
            id: "answer-1",
            attempt_id: "attempt-1",
            question_id: "q-mc",
            selected_option_ids: body.selected_option_ids ?? null,
            text_answer: null,
            saved_at: "2026-12-20T09:10:00Z",
            created_at: "2026-12-20T09:10:00Z",
            updated_at: "2026-12-20T09:10:00Z",
          });
        }
        throw new Error(`Unexpected request: ${method} ${url}`);
      })
    );
    const user = userEvent.setup();
    renderWithQuery(<StudentExamAttempt sessionId="session-1" />);

    await user.click(await screen.findByRole("radio", { name: /Alpha/ }));
    await waitFor(() => expect(savedPayloads).toHaveLength(1));
    // Change while the first save is still in flight.
    await user.click(screen.getByRole("radio", { name: /Beta/ }));
    expect(savedPayloads).toHaveLength(1);
    expect(maxInFlightForQuestion).toBe(1);
    if (releaseFirst.resolve) (releaseFirst.resolve as () => void)();
    await waitFor(() => expect(savedPayloads).toHaveLength(2));
    expect(savedPayloads[0].selected_option_ids).toEqual(["opt-a"]);
    expect(savedPayloads[1].selected_option_ids).toEqual(["opt-b"]);
    expect(maxInFlightForQuestion).toBe(1);
  });

  it("shows save failure and retries the latest answer", async () => {
    let attempts = 0;
    vi.stubGlobal(
      "fetch",
      setupFetch({
        attemptGet: () => jsonResponse(makeAttempt()),
        answerSave: (body, questionId) => {
          attempts += 1;
          if (attempts === 1) {
            return jsonResponse(
              { error: { code: "server_error", message: "Server error." } },
              500
            );
          }
          return jsonResponse({
            id: "answer-1",
            attempt_id: "attempt-1",
            question_id: questionId,
            selected_option_ids: body.selected_option_ids ?? null,
            text_answer: body.text_answer ?? null,
            saved_at: "2026-12-20T09:10:00Z",
            created_at: "2026-12-20T09:10:00Z",
            updated_at: "2026-12-20T09:10:00Z",
          });
        },
      })
    );
    const user = userEvent.setup();
    renderWithQuery(<StudentExamAttempt sessionId="session-1" />);

    await user.click(await screen.findByRole("radio", { name: /Alpha/ }));
    expect(
      await screen.findByRole("button", { name: /Retry saving answer 1/ })
    ).toBeInTheDocument();
    expect(screen.getByText(/Save failed/)).toBeInTheDocument();
    // Local selection is preserved after failure.
    expect(screen.getByRole("radio", { name: /Alpha/ })).toBeChecked();

    await user.click(
      screen.getByRole("button", { name: /Retry saving answer 1/ })
    );
    await waitFor(() => {
      expect(screen.getByText("Saved")).toBeInTheDocument();
    });
  });

  it("flushes pending text saves before submission", async () => {
    const order: string[] = [];
    let submitted = false;
    const submittedAttempt = makeAttempt({
      status: "submitted",
      submitted_at: "2026-12-20T09:30:00Z",
    });
    vi.stubGlobal(
      "fetch",
      setupFetch({
        attemptGet: () =>
          jsonResponse(submitted ? submittedAttempt : makeAttempt()),
        answerSave: (body, questionId) => {
          order.push(`save:${questionId}:${body.text_answer}`);
          return jsonResponse({
            id: "answer-3",
            attempt_id: "attempt-1",
            question_id: questionId,
            selected_option_ids: null,
            text_answer: body.text_answer ?? null,
            saved_at: "2026-12-20T09:10:00Z",
            created_at: "2026-12-20T09:10:00Z",
            updated_at: "2026-12-20T09:10:00Z",
          });
        },
        attemptSubmit: () => {
          order.push("submit");
          submitted = true;
          return jsonResponse(submittedAttempt);
        },
      })
    );
    const user = userEvent.setup();
    renderWithQuery(<StudentExamAttempt sessionId="session-1" />);

    const textarea = await screen.findByLabelText("Answer for question 3");
    await user.type(textarea, "final text");
    // Submit immediately before the debounce fires.
    await user.click(screen.getByRole("button", { name: "Submit exam" }));
    await user.click(await screen.findByRole("button", { name: "Submit" }));

    await waitFor(() => {
      expect(order).toContain("submit");
    });
    const saveIndex = order.findIndex((item) =>
      item.startsWith("save:q-text:final text")
    );
    expect(saveIndex).toBeGreaterThanOrEqual(0);
    expect(saveIndex).toBeLessThan(order.indexOf("submit"));
    expect(await screen.findByText(/finalized \(submitted\)/)).toBeInTheDocument();
  });

  it("keeps a finalized attempt read-only after refresh and shows the receipt", async () => {
    vi.stubGlobal(
      "fetch",
      setupFetch({
        attemptGet: () =>
          jsonResponse(
            makeAttempt({
              status: "submitted",
              submitted_at: "2026-12-20T09:30:00Z",
            })
          ),
        answers: () =>
          jsonResponse([
            {
              id: "answer-1",
              attempt_id: "attempt-1",
              question_id: "q-mc",
              selected_option_ids: ["opt-a"],
              text_answer: null,
              saved_at: "2026-12-20T09:05:00Z",
              created_at: "2026-12-20T09:05:00Z",
              updated_at: "2026-12-20T09:05:00Z",
            },
          ]),
      })
    );
    renderWithQuery(<StudentExamAttempt sessionId="session-1" />);

    expect(await screen.findByText(/finalized \(submitted\)/)).toBeInTheDocument();
    expect(await screen.findByText("Status: submitted")).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Alpha/ })).toBeDisabled();
    expect(
      screen.queryByRole("button", { name: "Submit exam" })
    ).not.toBeInTheDocument();
  });

  it("shows the server deadline and locks the attempt after it expires", async () => {
    vi.stubGlobal(
      "fetch",
      setupFetch({
        attemptGet: () => jsonResponse(makeAttempt()),
        answerSave: () =>
          jsonResponse(
            {
              error: {
                code: "attempt_expired",
                message: "Attempt has expired.",
              },
            },
            409
          ),
      })
    );
    const user = userEvent.setup();
    renderWithQuery(<StudentExamAttempt sessionId="session-1" />);

    expect(await screen.findByText(/Deadline:/)).toBeInTheDocument();
    await user.click(await screen.findByRole("radio", { name: /Alpha/ }));

    expect(
      await screen.findByText(/Time is up\. This attempt has expired/i)
    ).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Alpha/ })).toBeDisabled();
    expect(
      screen.queryByRole("button", { name: "Submit exam" })
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Retry saving answer 1/ })
    ).not.toBeInTheDocument();
  });
});
