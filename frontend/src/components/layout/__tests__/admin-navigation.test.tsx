import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { AdminLayout } from "@/components/layout/admin-layout";

vi.mock("next/navigation", () => ({
  usePathname: () => "/admin/dashboard",
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}));

vi.mock("@/features/auth/auth-context", () => ({
  useAuth: () => ({
    user: {
      id: "u1",
      email: "admin@example.com",
      full_name: "Admin User",
      role: "administrator",
      status: "active",
    },
    status: "authenticated",
    loading: false,
    isAuthenticated: true,
    login: vi.fn(),
    logout: vi.fn(),
  }),
}));

describe("Administrator navigation", () => {
  it("renders links to the administrator routes", () => {
    render(
      <AdminLayout>
        <div>Content</div>
      </AdminLayout>
    );

    const links = screen.getAllByRole("link");
    const hrefs = links.map((link) => link.getAttribute("href"));

    expect(hrefs).toContain("/admin/dashboard");
    expect(hrefs).toContain("/admin/users");
    expect(hrefs).toContain("/admin/exams");
    expect(hrefs).toContain("/admin/exam-sessions");
    expect(hrefs).toContain("/admin/monitoring");
    expect(hrefs).toContain("/admin/events");
    expect(screen.getByText("Content")).toBeInTheDocument();
  });
});
