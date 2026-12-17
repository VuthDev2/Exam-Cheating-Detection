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
});
