import { afterEach, describe, expect, it, vi } from "vitest";
import userEvent from "@testing-library/user-event";
import { screen, waitFor } from "@testing-library/react";
import { StudentSessionDetail } from "@/features/exam-sessions/student-session-detail";
import { jsonResponse, renderWithQuery } from "@/test/query";

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

function setupFetch(startStatus = 503) {
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    if (url.endsWith("/exam-sessions/session-1") && method === "GET") {
      return jsonResponse({
        id: "session-1",
        exam_id: "exam-1",
        scheduled_start: "2026-12-20T09:00:00Z",
        scheduled_end: "2026-12-20T10:00:00Z",
        status: "running",
        started_at: "2026-12-20T09:00:00Z",
        ended_at: null,
        created_at: "2026-12-10T10:00:00Z",
        updated_at: "2026-12-10T10:00:00Z",
      });
    }
    if (url.includes("/monitoring-notice-acknowledgement") && method === "GET") {
      return jsonResponse({ notice_version: "1", acknowledged: false, acknowledged_at: null });
    }
    if (url.includes("/monitoring-notice-acknowledgement") && method === "POST") {
      return jsonResponse({ notice_version: "1", acknowledged: true, acknowledged_at: "2026-12-20T09:00:00Z" });
    }
    if (url.includes("/monitoring-session") && method === "POST") {
      return jsonResponse({ error: { code: "service_unavailable", message: "Monitoring worker is unavailable." } }, startStatus);
    }
    throw new Error(`Unexpected request: ${method} ${url}`);
  });
}

describe("StudentSessionDetail", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    window.sessionStorage.clear();
  });

  it("shows an error when monitoring cannot start", async () => {
    vi.stubGlobal("fetch", setupFetch(503));
    const user = userEvent.setup();
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);

    expect(await screen.findByText(/Exam session/)).toBeInTheDocument();
    await user.click(
      screen.getByRole("checkbox", { name: /acknowledge/i })
    );
    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: /start monitoring/i })
      ).not.toBeDisabled();
    });
    await user.click(screen.getByRole("button", { name: /start monitoring/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeInTheDocument();
    });
  });

  it("shows monitoring notice before monitoring starts", async () => {
    vi.stubGlobal("fetch", setupFetch(503));
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);
    expect(await screen.findByText(/Monitoring notice/)).toBeInTheDocument();
    expect(screen.getByText(/version 1/i)).toBeInTheDocument();
  });

  it("keeps acknowledgement unchecked initially", async () => {
    vi.stubGlobal("fetch", setupFetch(503));
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);
    await screen.findByText(/Exam session/);
    const checkbox = screen.getByRole("checkbox", {
      name: /acknowledge/i,
    }) as HTMLInputElement;
    expect(checkbox.checked).toBe(false);
  });

  it("blocks monitoring initiation until acknowledgement", async () => {
    vi.stubGlobal("fetch", setupFetch(503));
    const user = userEvent.setup();
    renderWithQuery(<StudentSessionDetail sessionId="session-1" />);
    await screen.findByText(/Exam session/);
    const button = screen.getByRole("button", { name: /start monitoring/i });
    expect(button).toBeDisabled();
    await user.click(
      screen.getByRole("checkbox", { name: /acknowledge/i })
    );
    await waitFor(() => {
      expect(button).not.toBeDisabled();
    });
  });
});
