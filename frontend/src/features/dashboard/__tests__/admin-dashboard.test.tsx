import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AdminDashboard } from "@/features/dashboard/admin-dashboard";
import type { Exam, ExamSession, User } from "@/types";

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const users: User[] = [
  {
    id: "u1",
    email: "admin@example.com",
    full_name: "Admin User",
    role: "administrator",
    status: "active",
  },
  {
    id: "u2",
    email: "student@example.com",
    full_name: "Student User",
    role: "student",
    status: "active",
  },
  {
    id: "u3",
    email: "supervisor@example.com",
    full_name: "Supervisor User",
    role: "supervisor",
    status: "active",
  },
];

const exams: Exam[] = [
  {
    id: "exam-1",
    title: "Algebra Midterm",
    description: null,
    scheduled_start: "2026-12-20T09:00:00Z",
    scheduled_end: "2026-12-20T10:00:00Z",
    duration_minutes: 60,
    status: "published",
    created_by: "u1",
    created_at: "2026-12-10T10:00:00Z",
    updated_at: "2026-12-10T10:00:00Z",
  },
  {
    id: "exam-2",
    title: "Physics Final",
    description: null,
    scheduled_start: null,
    scheduled_end: null,
    duration_minutes: 90,
    status: "draft",
    created_by: "u1",
    created_at: "2026-12-11T10:00:00Z",
    updated_at: "2026-12-11T10:00:00Z",
  },
];

const sessions: ExamSession[] = [
  {
    id: "session-12345678",
    exam_id: "exam-1",
    scheduled_start: "2026-12-20T09:00:00Z",
    scheduled_end: "2026-12-20T10:00:00Z",
    status: "scheduled",
    started_at: null,
    ended_at: null,
    created_at: "2026-12-10T10:00:00Z",
    updated_at: "2026-12-10T10:00:00Z",
  },
];

function page<T>(items: T[], total: number, limit = 5, offset = 0) {
  return { items, total, limit, offset };
}

function renderDashboard() {
  const client = new QueryClient({
    defaultOptions: {
      queries: { retry: false, staleTime: 0 },
    },
  });
  return render(
    <QueryClientProvider client={client}>
      <AdminDashboard />
    </QueryClientProvider>
  );
}

function mockSuccessFetch() {
  return vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.includes("/users")) {
      return jsonResponse(users);
    }
    if (url.includes("/exams") && url.includes("status=published")) {
      return jsonResponse(page([], 2, 1));
    }
    if (url.includes("/exams") && url.includes("status=draft")) {
      return jsonResponse(page([], 1, 1));
    }
    if (url.includes("/exams") && url.includes("limit=1")) {
      return jsonResponse(page([], 3, 1));
    }
    if (url.includes("/exams") && url.includes("limit=5")) {
      return jsonResponse(page(exams, 3, 5));
    }
    if (url.includes("/exam-sessions")) {
      return jsonResponse(page(sessions, 1, 5));
    }
    throw new Error(`Unexpected request: ${url}`);
  });
}

describe("AdminDashboard", () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders metrics and tables from backend data", async () => {
    vi.stubGlobal("fetch", mockSuccessFetch());
    renderDashboard();

    expect(
      await screen.findByRole("heading", { name: "Dashboard" })
    ).toBeInTheDocument();

    const overview = screen.getByRole("region", {
      name: "Overview metrics",
    });

    const publishedCard = (
      await within(overview).findByText("Published exams")
    ).parentElement!;
    expect(await within(publishedCard).findByText("2")).toBeInTheDocument();

    const draftCard = within(overview).getByText("Draft exams").parentElement!;
    expect(within(draftCard).getByText("1")).toBeInTheDocument();

    const usersCard = within(overview).getByText("Users").parentElement!;
    expect(within(usersCard).getByText("3")).toBeInTheDocument();

    const sessionsCard = within(overview).getByText("Exam sessions").parentElement!;
    expect(within(sessionsCard).getByText("1")).toBeInTheDocument();

    expect(await screen.findByText("Algebra Midterm")).toBeInTheDocument();
    expect(screen.getByText("Physics Final")).toBeInTheDocument();
    expect(screen.getByText(/^session-/)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Refresh" })
    ).toBeInTheDocument();
  });

  it("shows loading states while requests are pending", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise<Response>(() => {}))
    );
    renderDashboard();

    expect(screen.getAllByRole("status").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Loading…").length).toBeGreaterThan(0);
  });

  it("shows empty states when the backend returns no records", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/users")) return jsonResponse([]);
        if (url.includes("/exam-sessions")) return jsonResponse(page([], 0));
        return jsonResponse(page([], 0, 1));
      })
    );
    renderDashboard();

    expect(await screen.findByText("No exam sessions yet")).toBeInTheDocument();
    expect(screen.getByText("No exams yet")).toBeInTheDocument();
    expect(screen.getAllByText("0").length).toBeGreaterThanOrEqual(4);
  });

  it("shows error and unavailable states when the API fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse(
          { error: { code: "internal_error", message: "Server error" } },
          500
        )
      )
    );
    renderDashboard();

    expect(
      (await screen.findAllByText("Something went wrong")).length
    ).toBeGreaterThan(0);
    expect(screen.getAllByText("Unavailable").length).toBe(4);
    expect(
      screen.getAllByText(
        "The server could not complete the request. Try again later."
      ).length
    ).toBeGreaterThan(0);
  });
});
