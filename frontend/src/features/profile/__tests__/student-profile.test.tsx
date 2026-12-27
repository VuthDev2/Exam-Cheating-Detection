import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { StudentProfile } from "@/features/profile/student-profile";

vi.mock("@/features/auth/auth-context", () => ({
  useAuth: () => ({
    user: {
      id: "student-1",
      email: "student@example.com",
      full_name: "Student User",
      role: "student",
      status: "active",
      created_at: "2026-01-10T09:00:00Z",
      updated_at: "2026-02-11T10:30:00Z",
    },
    status: "authenticated",
    loading: false,
    isAuthenticated: true,
    login: vi.fn(),
    logout: vi.fn(),
  }),
}));

describe("StudentProfile", () => {
  it("shows identity details and explains that the account is read-only", () => {
    render(<StudentProfile />);

    expect(screen.getByRole("heading", { name: "Profile" })).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Student User" })
    ).toBeInTheDocument();
    expect(screen.getByText("student@example.com")).toBeInTheDocument();
    expect(screen.getAllByText("Student").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("Active").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Account details")).toBeInTheDocument();
    expect(screen.getByText("Account access")).toBeInTheDocument();
    expect(
      screen.getByText(/Profile editing, password changes/i)
    ).toBeInTheDocument();
  });

  it("does not render edit or password buttons", () => {
    render(<StudentProfile />);

    expect(screen.queryByRole("button", { name: /edit/i })).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /password/i })
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});
