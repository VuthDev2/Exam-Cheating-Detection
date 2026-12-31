import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ResultFinalization } from "@/features/results/result-finalization";
import { jsonResponse, renderWithQuery } from "@/test/query";
import type {
  PendingFinalizationRead,
  PublicationRead,
  ResultRead,
} from "@/types";

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

const pendingItems: PendingFinalizationRead[] = [
  {
    attempt_id: "attempt-1",
    exam_title: "Result Exam",
    grading_status: "graded",
    needs_review: true,
  },
  {
    attempt_id: "attempt-2",
    exam_title: "Pending Exam",
    grading_status: "pending_manual",
    needs_review: true,
  },
];

function finalizedResult(overrides: Partial<ResultRead> = {}): ResultRead {
  return {
    attempt_id: "attempt-1",
    status: "finalized",
    awarded_marks: 4,
    max_marks: 5,
    percentage: 80,
    needs_review: false,
    finalized_at: "2026-12-26T10:00:00Z",
    finalized_by: "admin-1",
    published_at: null,
    published_by: null,
    snapshot: null,
    ...overrides,
  };
}

function setupFetch(options: { pendingStatus?: number } = {}) {
  let result: ResultRead | null = null;
  const publications: PublicationRead[] = [];

  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = (init?.method ?? "GET").toUpperCase();

    if (url.endsWith("/results/summary")) {
      return jsonResponse([]);
    }

    if (url.endsWith("/results/pending-finalization")) {
      if (options.pendingStatus && options.pendingStatus !== 200) {
        return jsonResponse(
          { error: { code: "forbidden", message: "Administrator role required." } },
          options.pendingStatus
        );
      }
      return jsonResponse(pendingItems);
    }

    const resultMatch = url.match(/\/exam-attempts\/([^/]+)\/result$/);
    if (resultMatch && method === "GET") {
      if (!result) {
        return jsonResponse(
          { error: { code: "not_found", message: "Result not found." } },
          404
        );
      }
      return jsonResponse(result);
    }

    const finalizeMatch = url.match(/\/exam-attempts\/([^/]+)\/finalize$/);
    if (finalizeMatch && method === "POST") {
      result = finalizedResult({ attempt_id: finalizeMatch[1] });
      return jsonResponse(result);
    }

    const publishMatch = url.match(/\/exam-attempts\/([^/]+)\/publish$/);
    if (publishMatch && method === "POST") {
      result = finalizedResult({
        attempt_id: publishMatch[1],
        status: "published",
        published_at: "2026-12-26T11:00:00Z",
        published_by: "admin-1",
      });
      publications.push({
        id: "pub-1",
        result_id: "result-1",
        published_by: "admin-1",
        published_at: "2026-12-26T11:00:00Z",
      });
      return jsonResponse(result);
    }

    const publicationsMatch = url.match(
      /\/exam-attempts\/([^/]+)\/publications$/
    );
    if (publicationsMatch && method === "GET") {
      return jsonResponse(publications);
    }

    throw new Error(`Unexpected request: ${method} ${url}`);
  });
}

describe("ResultFinalization (admin)", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.clearAllMocks();
  });

  it("lists attempts awaiting finalization with grading status", async () => {
    vi.stubGlobal("fetch", setupFetch());
    renderWithQuery(<ResultFinalization />);

    expect(await screen.findByText("Result Exam")).toBeInTheDocument();
    expect(screen.getByText("Pending Exam")).toBeInTheDocument();
    expect(screen.getByText(/graded · needs review/)).toBeInTheDocument();
    expect(
      screen.getByText(/pending_manual · needs review/)
    ).toBeInTheDocument();
  });

  it("shows the empty state when nothing awaits finalization", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => jsonResponse([]))
    );
    renderWithQuery(<ResultFinalization />);

    expect(
      await screen.findByText("No results are waiting for finalization.")
    ).toBeInTheDocument();
  });

  it("shows an incomplete grading state before a result exists", async () => {
    vi.stubGlobal("fetch", setupFetch());
    const user = userEvent.setup();
    renderWithQuery(<ResultFinalization />);

    await user.click(await screen.findByText("Pending Exam"));
    expect(
      await screen.findByText("Finalize to create a result.")
    ).toBeInTheDocument();
  });

  it("finalizes a result and shows marks and percentage", async () => {
    const fetchMock = setupFetch();
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    renderWithQuery(<ResultFinalization />);

    await user.click(await screen.findByText("Result Exam"));
    await user.click(await screen.findByRole("button", { name: "Finalize" }));

    expect(await screen.findByText("4 / 5")).toBeInTheDocument();
    expect(screen.getByText(/80% · finalized/)).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) =>
          String(url).endsWith("/exam-attempts/attempt-1/finalize") &&
          (init?.method ?? "GET").toUpperCase() === "POST"
      )
    ).toBe(true);
  });

  it("publishes only after confirmation and shows publication history", async () => {
    const fetchMock = setupFetch();
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    renderWithQuery(<ResultFinalization />);

    await user.click(await screen.findByText("Result Exam"));
    await user.click(await screen.findByRole("button", { name: "Finalize" }));
    await user.click(await screen.findByRole("button", { name: "Publish" }));

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Publish result")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalledWith(
      expect.stringContaining("/publish"),
      expect.objectContaining({ method: "POST" })
    );

    await user.click(within(dialog).getByRole("button", { name: "Publish" }));

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([url, init]) =>
            String(url).endsWith("/exam-attempts/attempt-1/publish") &&
            (init?.method ?? "GET").toUpperCase() === "POST"
        )
      ).toBe(true);
    });
    expect(await screen.findByText(/published/)).toBeInTheDocument();
    expect(screen.queryByText("No publications yet.")).not.toBeInTheDocument();
  });

  it("shows an API error state when listing is forbidden", async () => {
    vi.stubGlobal("fetch", setupFetch({ pendingStatus: 403 }));
    renderWithQuery(<ResultFinalization />);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeInTheDocument();
    });
    expect(
      screen.getByText("You do not have permission to perform this action.")
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Try again/i })
    ).toBeInTheDocument();
  });
});
