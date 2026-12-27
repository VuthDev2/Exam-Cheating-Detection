import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { StudentDashboard } from "@/features/dashboard/student-dashboard";
import { jsonResponse, renderWithQuery } from "@/test/query";
import { makeContext, makeSession } from "@/test/student-fixtures";

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

vi.mock("@/features/auth/auth-context", () => ({
  useAuth: () => ({
    user: {
      id: "student-1",
      email: "student@example.com",
      full_name: "Student User",
      role: "student",
      status: "active",
    },
    status: "authenticated",
    loading: false,
    isAuthenticated: true,
    login: vi.fn(),
    logout: vi.fn(),
  }),
}));

function setupFetch(sessions = [makeSession()]) {
  return vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith("/me/exam-sessions")) {
      return jsonResponse(sessions);
    }
    if (url.includes("/exam-sessions/") && url.endsWith("/student-context")) {
      const id = url.split("/exam-sessions/")[1].split("/student-context")[0];
      const session = sessions.find((item) => item.id === id);
      return jsonResponse(
        makeContext(id, {
          title:
            id === "session-1"
              ? "Data Structures Final"
              : id === "session-2"
                ? "Algorithms Midterm"
                : "Operating Systems Final",
          sessionStatus: session?.status ?? "scheduled",
          scheduledStart: session?.scheduled_start,
          scheduledEnd: session?.scheduled_end,
        })
      );
    }
    throw new Error(`Unexpected request: ${url}`);
  });
}

describe("StudentDashboard", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows the next exam, its exam title, and assigned sessions", async () => {
    vi.stubGlobal("fetch", setupFetch());
    renderWithQuery(<StudentDashboard />);

    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Data Structures Final",
      })
    ).toBeInTheDocument();
    expect(screen.getByText("Active exam now")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /Open session for Data Structures Final/i })
    ).toHaveAttribute("href", "/student/exams/session-1");
  });

  it("shows one primary action for a scheduled session", async () => {
    const scheduled = makeSession({
      id: "session-2",
      status: "scheduled",
      started_at: null,
      scheduled_start: "2026-12-28T09:00:00Z",
      scheduled_end: "2026-12-28T10:00:00Z",
    });
    vi.stubGlobal("fetch", setupFetch([scheduled]));
    renderWithQuery(<StudentDashboard />);

    expect(await screen.findByText("Next exam")).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Algorithms Midterm",
      })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /View session for Algorithms Midterm/i })
    ).toHaveAttribute("href", "/student/exams/session-2");
  });

  it("shows an empty state when no sessions are assigned", async () => {
    vi.stubGlobal("fetch", setupFetch([]));
    renderWithQuery(<StudentDashboard />);

    expect(
      await screen.findByText("No exams assigned yet")
    ).toBeInTheDocument();
  });

  it("shows an error state with retry when loading fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new Error("offline");
      })
    );
    renderWithQuery(<StudentDashboard />);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeInTheDocument();
    });
    expect(
      screen.getByRole("button", { name: /Try again/i })
    ).toBeInTheDocument();
  });
});
