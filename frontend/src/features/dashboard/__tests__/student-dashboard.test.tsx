import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { StudentDashboard } from "@/features/dashboard/student-dashboard";
import { jsonResponse, renderWithQuery } from "@/test/query";

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

function setupFetch() {
  return vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.includes("/me/exam-sessions")) {
      return jsonResponse([
        {
          id: "session-1",
          exam_id: "exam-1",
          scheduled_start: "2026-12-20T09:00:00Z",
          scheduled_end: "2026-12-20T10:00:00Z",
          status: "running",
          started_at: "2026-12-20T09:00:00Z",
          ended_at: null,
          created_at: "2026-12-10T10:00:00Z",
          updated_at: "2026-12-10T10:00:00Z",
        },
      ]);
    }
    if (url.includes("/me/monitoring-sessions")) {
      return jsonResponse({ items: [], total: 0, limit: 10, offset: 0 });
    }
    throw new Error(`Unexpected request: ${url}`);
  });
}

describe("StudentDashboard", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows assigned exam sessions", async () => {
    vi.stubGlobal("fetch", setupFetch());
    renderWithQuery(<StudentDashboard />);

    await waitFor(() => {
      expect(screen.getByText(/session-/)).toBeInTheDocument();
    });
  });
});
