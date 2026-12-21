import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { SupervisorLayout } from "@/components/layout/supervisor-layout";

vi.mock("next/navigation", () => ({
  usePathname: () => "/supervisor/dashboard",
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}));

vi.mock("@/features/auth/auth-context", () => ({
  useAuth: () => ({
    user: {
      id: "u1",
      email: "sup@example.com",
      full_name: "Supervisor User",
      role: "supervisor",
      status: "active",
    },
    status: "authenticated",
    loading: false,
    isAuthenticated: true,
    login: vi.fn(),
    logout: vi.fn(),
  }),
}));

describe("Supervisor navigation", () => {
  it("renders links to the supervisor routes", () => {
    render(
      <SupervisorLayout>
        <div>Content</div>
      </SupervisorLayout>
    );

    const links = screen.getAllByRole("link");
    const hrefs = links.map((link) => link.getAttribute("href"));

    expect(hrefs).toContain("/supervisor/dashboard");
    expect(hrefs).toContain("/supervisor/exams");
    expect(hrefs).toContain("/supervisor/monitoring");
    expect(hrefs).toContain("/supervisor/reviews");
    expect(hrefs).toContain("/supervisor/history");
    expect(screen.getByText("Content")).toBeInTheDocument();
  });

  it("uses labels that match the supervisor page titles and groups them", () => {
    render(
      <SupervisorLayout>
        <div>Content</div>
      </SupervisorLayout>
    );

    expect(screen.getByText("Overview")).toBeInTheDocument();
    expect(screen.getByText("Exam sessions")).toBeInTheDocument();
    expect(screen.getByText("Review")).toBeInTheDocument();

    expect(
      screen.getByRole("link", { name: "Assigned exam sessions" })
    ).toHaveAttribute("href", "/supervisor/exams");
    expect(
      screen.getByRole("link", { name: "Event review" })
    ).toHaveAttribute("href", "/supervisor/reviews");
    expect(
      screen.getByRole("link", { name: "Review history" })
    ).toHaveAttribute("href", "/supervisor/history");
  });

  it("does not expose administrator or unbacked destinations", () => {
    render(
      <SupervisorLayout>
        <div>Content</div>
      </SupervisorLayout>
    );

    const hrefs = screen
      .getAllByRole("link")
      .map((link) => link.getAttribute("href"));

    expect(hrefs.every((href) => !href?.startsWith("/admin"))).toBe(true);
    expect(hrefs).not.toContain("/supervisor/users");
    expect(hrefs).not.toContain("/supervisor/exam-sessions");
    expect(hrefs).not.toContain("/supervisor/sessions");
    expect(hrefs).not.toContain("/supervisor/events");
  });
});
