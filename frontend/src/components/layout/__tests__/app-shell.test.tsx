import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { AdminLayout } from "@/components/layout/admin-layout";
import { SupervisorLayout } from "@/components/layout/supervisor-layout";

const state = vi.hoisted(() => ({ pathname: "/admin/dashboard" }));

vi.mock("next/navigation", () => ({
  usePathname: () => state.pathname,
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

beforeEach(() => {
  state.pathname = "/admin/dashboard";
  document.body.style.overflow = "";
});

function renderAdmin() {
  return render(
    <AdminLayout>
      <div>Content</div>
    </AdminLayout>
  );
}

function openDrawer() {
  const trigger = screen.getByRole("button", { name: "Open navigation" });
  fireEvent.click(trigger);
  const dialog = screen.getByRole("dialog", { name: "Navigation menu" });
  return { trigger, dialog };
}

describe("AppShell mobile drawer", () => {
  it("renders closed by default with correct trigger attributes", () => {
    renderAdmin();
    const trigger = screen.getByRole("button", { name: "Open navigation" });

    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(trigger).toHaveAttribute("aria-controls", "app-mobile-navigation");
    expect(
      screen.queryByRole("dialog", { name: "Navigation menu" })
    ).not.toBeInTheDocument();
  });

  it("opens as a modal dialog, focuses the close button and locks page scroll", () => {
    renderAdmin();
    const { trigger, dialog } = openDrawer();

    expect(trigger).toHaveAttribute("aria-expanded", "true");
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(
      within(dialog).getByRole("button", { name: "Close navigation" })
    ).toHaveFocus();
    expect(document.body.style.overflow).toBe("hidden");
  });

  it("closes on Escape and returns focus to the trigger", () => {
    renderAdmin();
    const { trigger, dialog } = openDrawer();

    fireEvent.keyDown(document, { key: "Escape" });

    expect(
      screen.queryByRole("dialog", { name: "Navigation menu" })
    ).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
    expect(document.body.style.overflow).toBe("");
    expect(dialog.isConnected).toBe(false);
  });

  it("closes on outside click", () => {
    renderAdmin();
    openDrawer();

    fireEvent.click(screen.getByTestId("navigation-backdrop"));

    expect(
      screen.queryByRole("dialog", { name: "Navigation menu" })
    ).not.toBeInTheDocument();
    expect(document.body.style.overflow).toBe("");
  });

  it("closes when a navigation destination is selected", () => {
    renderAdmin();
    const { dialog } = openDrawer();

    fireEvent.click(within(dialog).getByRole("link", { name: "Users" }));

    expect(
      screen.queryByRole("dialog", { name: "Navigation menu" })
    ).not.toBeInTheDocument();
  });

  it("traps Tab and Shift+Tab inside the drawer", () => {
    renderAdmin();
    const { dialog } = openDrawer();

    const focusable = Array.from(
      dialog.querySelectorAll<HTMLElement>(
        'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])'
      )
    );
    const first = focusable[0];
    const last = focusable[focusable.length - 1];

    last.focus();
    fireEvent.keyDown(document, { key: "Tab" });
    expect(first).toHaveFocus();

    first.focus();
    fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
    expect(last).toHaveFocus();
  });

  it("marks background content inert while the drawer is open", () => {
    renderAdmin();
    openDrawer();

    expect(
      document.getElementById("app-desktop-navigation")
    ).toHaveAttribute("inert");
    expect(screen.getByText("Content").closest("[inert]")).not.toBeNull();
  });

  it("keeps visible profile text in the menu trigger name and uses a banner landmark", () => {
    renderAdmin();
    const desktopNav = document.getElementById("app-desktop-navigation");
    expect(desktopNav?.tagName).toBe("HEADER");
    const trigger = within(desktopNav as HTMLElement).getByRole("button", {
      name: "Open profile menu: AU Admin User Administrator",
    });
    expect(trigger).toHaveAttribute("aria-haspopup", "menu");
    expect(trigger).toHaveAccessibleName(/Admin User Administrator/);
  });
});

describe("AppShell breadcrumbs", () => {
  it("uses route metadata for administrator detail routes", () => {
    state.pathname = "/admin/users/user-1";
    renderAdmin();

    const breadcrumb = screen.getByRole("navigation", { name: "Breadcrumb" });
    expect(within(breadcrumb).getByText("Administration")).toBeInTheDocument();
    expect(
      within(breadcrumb).getByRole("link", { name: "Users" })
    ).toHaveAttribute("href", "/admin/users");
    expect(within(breadcrumb).getByText("User details")).toHaveAttribute(
      "aria-current",
      "page"
    );
  });

  it("uses supervisor route metadata and labels for detail routes", () => {
    state.pathname = "/supervisor/exams/session-1";
    render(
      <SupervisorLayout>
        <div>Content</div>
      </SupervisorLayout>
    );

    const breadcrumb = screen.getByRole("navigation", { name: "Breadcrumb" });
    expect(
      within(breadcrumb).getByRole("link", {
        name: "Assigned exam sessions",
      })
    ).toHaveAttribute("href", "/supervisor/exams");
    expect(within(breadcrumb).getByText("Session details")).toHaveAttribute(
      "aria-current",
      "page"
    );
  });
});
