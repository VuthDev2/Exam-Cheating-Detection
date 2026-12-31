import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StudentResults } from "@/features/results/student-results";
import { jsonResponse, renderWithQuery } from "@/test/query";
import type { StudentResultRead } from "@/types";

const publishedResults: StudentResultRead[] = [
  {
    attempt_id: "attempt-1",
    exam_title: "Data Structures Final",
    awarded_marks: 4,
    max_marks: 5,
    percentage: 80,
    published_at: "2026-12-26T11:00:00Z",
  },
];

function setupFetch(options: {
  listStatus?: number;
  detailStatus?: number;
} = {}) {
  return vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith("/me/results")) {
      if (options.listStatus && options.listStatus !== 200) {
        return jsonResponse(
          { error: { code: "forbidden", message: "Student role required." } },
          options.listStatus
        );
      }
      return jsonResponse(publishedResults);
    }
    const reviewMatch = url.match(/\/me\/results\/([^/]+)\/review$/);
    if (reviewMatch) {
      const found = publishedResults.find(
        (item) => item.attempt_id === reviewMatch[1]
      );
      if (!found) {
        return jsonResponse(
          { error: { code: "not_found", message: "Result not found." } },
          404
        );
      }
      return jsonResponse({ ...found, questions: [] });
    }
    const detailMatch = url.match(/\/me\/results\/([^/]+)$/);
    if (detailMatch) {
      if (options.detailStatus && options.detailStatus !== 200) {
        return jsonResponse(
          { error: { code: "not_found", message: "Result not found." } },
          options.detailStatus
        );
      }
      const found = publishedResults.find(
        (item) => item.attempt_id === detailMatch[1]
      );
      if (!found) {
        return jsonResponse(
          { error: { code: "not_found", message: "Result not found." } },
          404
        );
      }
      return jsonResponse(found);
    }
    throw new Error(`Unexpected request: ${url}`);
  });
}

describe("StudentResults", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows an unpublished state when no results are published", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => jsonResponse([])));
    renderWithQuery(<StudentResults />);

    expect(
      await screen.findByText("No published results are available yet.")
    ).toBeInTheDocument();
    expect(screen.queryByText(/%/)).not.toBeInTheDocument();
  });

  it("lists published results and opens the result detail", async () => {
    vi.stubGlobal("fetch", setupFetch());
    const user = userEvent.setup();
    renderWithQuery(<StudentResults />);

    const item = await screen.findByText("Data Structures Final");
    expect(screen.getByText(/4 \/ 5/)).toBeInTheDocument();
    expect(screen.getByText(/80%/)).toBeInTheDocument();

    await user.click(item);
    expect(
      await screen.findByText("4 / 5", { selector: "p" })
    ).toBeInTheDocument();
    expect(screen.getByText(/^Published /)).toBeInTheDocument();
  });

  it("shows an unavailable state when the result detail cannot be loaded", async () => {
    vi.stubGlobal("fetch", setupFetch({ detailStatus: 404 }));
    const user = userEvent.setup();
    renderWithQuery(<StudentResults />);

    await user.click(await screen.findByText("Data Structures Final"));
    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeInTheDocument();
    });
    expect(screen.getByText("Result not found.")).toBeInTheDocument();
  });

  it("shows an API error state when the list request fails", async () => {
    vi.stubGlobal("fetch", setupFetch({ listStatus: 403 }));
    renderWithQuery(<StudentResults />);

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
