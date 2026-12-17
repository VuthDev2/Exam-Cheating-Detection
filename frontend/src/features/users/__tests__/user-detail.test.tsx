import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { UserDetail } from "@/features/users/user-detail";
import { jsonResponse, renderWithQuery } from "@/test/query";
import type { User } from "@/types";

const { pushMock } = vi.hoisted(() => ({ pushMock: vi.fn() }));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock, replace: vi.fn() }),
}));

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

function initialUser(): User {
  return {
    id: "user-1",
    email: "admin@example.com",
    full_name: "Admin User",
    role: "administrator",
    status: "active",
    created_at: "2026-12-10T10:00:00Z",
    updated_at: "2026-12-10T10:00:00Z",
  };
}

describe("UserDetail", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    pushMock.mockReset();
  });

  it("shows user details and updates the edit form", async () => {
    let current = initialUser();
    const patchBodies: unknown[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/users/user-1") && init?.method === "PATCH") {
          const body = JSON.parse(String(init.body));
          patchBodies.push(body);
          current = { ...current, ...body, updated_at: "2026-12-11T10:00:00Z" };
          return jsonResponse(current);
        }
        return jsonResponse(current);
      })
    );
    const user = userEvent.setup();

    renderWithQuery(<UserDetail userId="user-1" />);

    expect(await screen.findByText("Admin User")).toBeInTheDocument();
    expect(screen.getAllByText("admin@example.com").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Administrator").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Active").length).toBeGreaterThan(0);
    expect(screen.getByText("user-1")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Edit" }));
    const dialog = await screen.findByRole("dialog");

    const nameInput = within(dialog).getByLabelText("Full name");
    await user.clear(nameInput);
    await user.type(nameInput, "Updated Admin");
    await user.click(
      within(dialog).getByRole("button", { name: "Save changes" })
    );

    await waitFor(() => {
      expect(patchBodies).toEqual([
        {
          full_name: "Updated Admin",
          role: "administrator",
          status: "active",
        },
      ]);
    });
    expect(await screen.findByText("Updated Admin")).toBeInTheDocument();
  });

  it("confirms deactivation and deletion", async () => {
    let current = initialUser();
    let patchBody: unknown = null;
    let deleteCalled = false;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/users/user-1") && init?.method === "PATCH") {
          patchBody = JSON.parse(String(init.body));
          current = {
            ...current,
            ...(patchBody as Partial<User>),
          };
          return jsonResponse(current);
        }
        if (url.endsWith("/users/user-1") && init?.method === "DELETE") {
          deleteCalled = true;
          return new Response(null, { status: 204 });
        }
        return jsonResponse(current);
      })
    );
    const user = userEvent.setup();

    renderWithQuery(<UserDetail userId="user-1" />);
    await screen.findByText("Admin User");

    await user.click(screen.getByRole("button", { name: "Deactivate" }));
    const deactivateDialog = await screen.findByRole("dialog");
    expect(
      within(deactivateDialog).getByText("Deactivate user")
    ).toBeInTheDocument();
    await user.click(
      within(deactivateDialog).getByRole("button", { name: "Deactivate" })
    );

    await waitFor(() => {
      expect(patchBody).toEqual({ status: "disabled" });
    });
    expect(await screen.findByRole("button", { name: "Activate" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Delete" }));
    const deleteDialog = await screen.findByRole("dialog");
    expect(within(deleteDialog).getByText("Delete user")).toBeInTheDocument();
    await user.click(
      within(deleteDialog).getByRole("button", { name: "Delete" })
    );

    await waitFor(() => {
      expect(deleteCalled).toBe(true);
      expect(pushMock).toHaveBeenCalledWith("/admin/users");
    });
  });

  it("shows a permission error state for the detail query", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse(
          { error: { code: "forbidden", message: "Insufficient permissions." } },
          403
        )
      )
    );
    renderWithQuery(<UserDetail userId="user-1" />);

    expect(
      await screen.findByText(
        "You do not have permission to perform this action."
      )
    ).toBeInTheDocument();
  });
});
