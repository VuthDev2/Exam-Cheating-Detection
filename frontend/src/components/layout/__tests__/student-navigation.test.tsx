import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { StudentLayout } from "@/components/layout/student-layout";

vi.mock("next/navigation", () => ({
  usePathname: () => "/student/dashboard",
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}));

vi.mock("@/features/auth/auth-context", () => ({
  useAuth: () => ({
    user: {
      id: "s1",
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

describe("Student navigation", () => {
  it("renders links to the student routes", () => {
    render(
      <StudentLayout>
        <div>Content</div>
      </StudentLayout>
    );

    const links = screen.getAllByRole("link");
    const hrefs = links.map((link) => link.getAttribute("href"));

    expect(hrefs).toContain("/student/dashboard");
    expect(hrefs).toContain("/student/exams");
    expect(hrefs).toContain("/student/history");
    expect(hrefs).toContain("/student/profile");
    expect(screen.getByText("Content")).toBeInTheDocument();
  });
});
