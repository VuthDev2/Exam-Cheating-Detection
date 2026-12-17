import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { UsersManagement } from "@/features/users/users-management";
import { jsonResponse, renderWithQuery } from "@/test/query";
import type { User } from "@/types";

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

function makeUser(index: number): User {
  return {
    id: `user-${index}`,
    email: `user${index}@example.com`,
    full_name: `User ${index}`,
    role: index === 1 ? "administrator" : "student",
    status: index === 2 ? "disabled" : "active",
    created_at: "2026-12-10T10:00:00Z",
    updated_at: "2026-12-10T10:00:00Z",
  };
}

const users = Array.from({ length: 11 }, (_, index) => makeUser(index + 1));

describe("UsersManagement", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("lists users, shows role/status, and paginates", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("offset=10")) {
        return jsonResponse([users[10]]);
      }
      return jsonResponse(users);
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    renderWithQuery(<UsersManagement />);

    expect(await screen.findByText("User 1")).toBeInTheDocument();
    expect(screen.getByText("User 10")).toBeInTheDocument();
    expect(screen.queryByText("User 11")).not.toBeInTheDocument();
    expect(screen.getAllByText("Administrator").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Disabled").length).toBeGreaterThan(0);

    const firstView = screen.getAllByRole("link", { name: "View" })[0];
    expect(firstView).toHaveAttribute("href", "/admin/users/user-1");

    await user.click(screen.getByRole("button", { name: "Next page" }));

    expect(await screen.findByText("User 11")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("applies role and status filters with backend query parameters", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      void input;
      return jsonResponse([]);
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    renderWithQuery(<UsersManagement />);
    expect(await screen.findByText("No users found")).toBeInTheDocument();

    await user.click(screen.getByRole("combobox", { name: "Filter by role" }));
    await user.click(screen.getByRole("option", { name: "Supervisor" }));

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([input]) =>
          String(input).includes("role=supervisor")
        )
      ).toBe(true);
    });

    await user.click(
      screen.getByRole("combobox", { name: "Filter by status" })
    );
    await user.click(screen.getByRole("option", { name: "Disabled" }));

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([input]) => {
          const url = String(input);
          return url.includes("role=supervisor") && url.includes("status=disabled");
        })
      ).toBe(true);
    });
  });

  it("validates and submits the create-user form", async () => {
    let createdBody: unknown = null;
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/users") && init?.method === "POST") {
          createdBody = JSON.parse(String(init.body));
          return jsonResponse({ ...users[0], ...(createdBody as object) }, 201);
        }
        return jsonResponse(users.slice(0, 1));
      }
    );
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    renderWithQuery(<UsersManagement />);
    await screen.findByText("User 1");

    await user.click(screen.getByRole("button", { name: /create user/i }));

    const dialog = await screen.findByRole("dialog");
    await user.click(
      within(dialog).getByRole("button", { name: "Create user" })
    );
    expect(await within(dialog).findByText("Email is required.")).toBeInTheDocument();
    expect(within(dialog).getByText("Full name is required.")).toBeInTheDocument();
    expect(within(dialog).getByText("Password is required.")).toBeInTheDocument();

    await user.type(within(dialog).getByLabelText("Email"), "new@example.com");
    await user.type(within(dialog).getByLabelText("Full name"), "New User");
    await user.type(within(dialog).getByLabelText("Password"), "secret123");
    await user.click(
      within(dialog).getByRole("button", { name: "Create user" })
    );

    await waitFor(() => {
      expect(createdBody).toEqual({
        email: "new@example.com",
        full_name: "New User",
        password: "secret123",
        role: "student",
      });
    });
  });

  it("shows loading, empty, and permission error states", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise<Response>(() => {}))
    );
    const loading = renderWithQuery(<UsersManagement />);
    expect(screen.getByText("Loading…")).toBeInTheDocument();
    loading.unmount();

    vi.stubGlobal("fetch", vi.fn(async () => jsonResponse([])));
    const empty = renderWithQuery(<UsersManagement />);
    expect(await screen.findByText("No users found")).toBeInTheDocument();
    empty.unmount();

    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse(
          { error: { code: "forbidden", message: "Insufficient permissions." } },
          403
        )
      )
    );
    renderWithQuery(<UsersManagement />);
    expect(
      await screen.findByText(
        "You do not have permission to perform this action."
      )
    ).toBeInTheDocument();
  });
});
