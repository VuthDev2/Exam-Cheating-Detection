import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { StudentLayout } from "@/components/layout/student-layout";

const state = vi.hoisted(() => ({
  pathname: "/student/dashboard",
  logout: vi.fn(),
  replace: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => state.pathname,
  useRouter: () => ({ replace: state.replace, push: vi.fn() }),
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
    logout: state.logout,
  }),
}));

beforeEach(() => {
  state.pathname = "/student/dashboard";
  state.logout.mockReset();
  state.replace.mockReset();
  document.body.style.overflow = "";
});

function renderLayout() {
  return render(
    <StudentLayout>
      <div>Content</div>
    </StudentLayout>
  );
}

describe("Student navigation", () => {
  it("renders the four student routes and marks the active page", () => {
    renderLayout();

    expect(screen.getByText("KIT Exam")).toBeInTheDocument();
    expect(screen.getByText("Student portal")).toBeInTheDocument();

    const nav = screen.getByRole("navigation", { name: "Primary navigation" });
    expect(within(nav).getByRole("link", { name: "Dashboard" })).toHaveAttribute(
      "aria-current",
      "page"
    );
    expect(within(nav).getByRole("link", { name: "My exams" })).toHaveAttribute(
      "href",
      "/student/exams"
    );
    expect(within(nav).getByRole("link", { name: "History" })).toHaveAttribute(
      "href",
      "/student/history"
    );
    expect(within(nav).getByRole("link", { name: "Profile" })).toHaveAttribute(
      "href",
      "/student/profile"
    );
    expect(screen.getByText("Content")).toBeInTheDocument();
  });

  it("marks My exams active for a session detail route", () => {
    state.pathname = "/student/exams/session-1";
    renderLayout();

    const nav = screen.getByRole("navigation", { name: "Primary navigation" });
    expect(within(nav).getByRole("link", { name: "My exams" })).toHaveAttribute(
      "aria-current",
      "page"
    );
    expect(
      within(nav).getByRole("link", { name: "Dashboard" })
    ).not.toHaveAttribute("aria-current");
  });

  it("keeps navigation simple and free of internal monitoring terms", () => {
    renderLayout();

    const nav = screen.getByRole("navigation", { name: "Primary navigation" });
    const linkText = within(nav)
      .getAllByRole("link")
      .map((link) => link.textContent ?? "")
      .join(" ");

    expect(linkText).not.toMatch(/monitor|worker|admin/i);
    expect(screen.queryByText("Overview")).not.toBeInTheDocument();
    expect(screen.queryByText("Exams")).not.toBeInTheDocument();
    expect(screen.queryByText("Account")).not.toBeInTheDocument();
  });

  it("does not expose administrator or supervisor destinations", () => {
    renderLayout();

    const hrefs = screen
      .getAllByRole("link")
      .map((link) => link.getAttribute("href"));

    expect(hrefs.every((href) => !href?.startsWith("/admin"))).toBe(true);
    expect(hrefs.every((href) => !href?.startsWith("/supervisor"))).toBe(true);
  });

  it("opens an accessible account menu trigger", () => {
    renderLayout();
    const trigger = screen.getByRole("button", {
      name: "Open account menu: SU Student User student@example.com",
    });
    expect(trigger).toHaveAttribute("aria-haspopup", "menu");
    expect(trigger).toHaveAccessibleName(/Student User student@example.com/);
    expect(screen.getByText("Student User")).toBeInTheDocument();
  });
});

describe("Student mobile navigation", () => {
  it("opens as a modal drawer, traps focus, and closes on Escape", () => {
    renderLayout();
    const trigger = screen.getByRole("button", { name: "Open navigation" });
    expect(trigger).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(trigger);
    const dialog = screen.getByRole("dialog", { name: "Navigation menu" });
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(
      within(dialog).getByRole("button", { name: "Close navigation" })
    ).toHaveFocus();
    expect(document.body.style.overflow).toBe("hidden");
    expect(
      within(dialog).getByRole("link", { name: "My exams" })
    ).toHaveAttribute("href", "/student/exams");

    fireEvent.keyDown(document, { key: "Escape" });
    expect(
      screen.queryByRole("dialog", { name: "Navigation menu" })
    ).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
    expect(document.body.style.overflow).toBe("");
  });

  it("closes when a destination is selected and when the backdrop is clicked", () => {
    renderLayout();
    fireEvent.click(screen.getByRole("button", { name: "Open navigation" }));
    let dialog = screen.getByRole("dialog", { name: "Navigation menu" });
    fireEvent.click(within(dialog).getByRole("link", { name: "History" }));
    expect(
      screen.queryByRole("dialog", { name: "Navigation menu" })
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Open navigation" }));
    dialog = screen.getByRole("dialog", { name: "Navigation menu" });
    expect(dialog).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("student-navigation-backdrop"));
    expect(
      screen.queryByRole("dialog", { name: "Navigation menu" })
    ).not.toBeInTheDocument();
  });

  it("signs out from the mobile drawer", () => {
    renderLayout();
    fireEvent.click(screen.getByRole("button", { name: "Open navigation" }));
    const dialog = screen.getByRole("dialog", { name: "Navigation menu" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Sign out" }));

    expect(state.logout).toHaveBeenCalledTimes(1);
    expect(state.replace).toHaveBeenCalledWith("/login");
  });
});
