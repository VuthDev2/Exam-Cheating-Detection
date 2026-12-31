import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { RoleGuard } from "@/features/auth/role-guard";
import type { AuthStatus, Role, User } from "@/types";

const { replaceMock, authState } = vi.hoisted(() => ({
  replaceMock: vi.fn(),
  authState: {
    user: null as User | null,
    status: "unauthenticated" as AuthStatus,
    restoring: false,
  },
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: replaceMock }),
}));

vi.mock("@/features/auth/auth-context", () => ({
  useAuth: () => ({
    user: authState.user,
    status: authState.status,
    restoring: authState.restoring,
    loading: false,
    isAuthenticated: authState.status === "authenticated",
    login: vi.fn(),
    logout: vi.fn(),
  }),
}));

function user(role: string): User {
  return {
    id: "user-1",
    email: "user@example.com",
    full_name: "Test User",
    role: role as Role,
    status: "active",
  };
}

function renderGuard(allowed: Role[] = ["administrator"]) {
  return render(
    <RoleGuard allowed={allowed}>
      <div>Protected content</div>
    </RoleGuard>
  );
}

describe("RoleGuard", () => {
  beforeEach(() => {
    replaceMock.mockReset();
    authState.user = null;
    authState.status = "unauthenticated";
    authState.restoring = false;
  });

  it("redirects unauthenticated users to login", async () => {
    renderGuard();

    await waitFor(() => {
      expect(replaceMock).toHaveBeenCalledWith("/login");
    });
    expect(screen.queryByText("Protected content")).not.toBeInTheDocument();
  });

  it("waits while a saved session is restored and does not redirect", async () => {
    authState.status = "unauthenticated";
    authState.restoring = true;
    renderGuard();

    expect(screen.getByText("Checking access…")).toBeInTheDocument();
    expect(replaceMock).not.toHaveBeenCalled();
  });

  it("redirects an expired session to login with a reason", async () => {
    authState.status = "expired";
    renderGuard();

    await waitFor(() => {
      expect(replaceMock).toHaveBeenCalledWith("/login?reason=expired");
    });
    expect(screen.queryByText("Protected content")).not.toBeInTheDocument();
  });

  it("redirects a wrong role to its own dashboard", async () => {
    authState.user = user("student");
    authState.status = "authenticated";
    renderGuard(["administrator"]);

    await waitFor(() => {
      expect(replaceMock).toHaveBeenCalledWith("/student/dashboard");
    });
    expect(screen.queryByText("Protected content")).not.toBeInTheDocument();
  });

  it("redirects an unsupported role to the unauthorized page", async () => {
    authState.user = user("auditor");
    authState.status = "authenticated";
    renderGuard();

    await waitFor(() => {
      expect(replaceMock).toHaveBeenCalledWith("/unauthorized");
    });
    expect(screen.queryByText("Protected content")).not.toBeInTheDocument();
  });

  it("renders protected content for an allowed role and does not redirect", async () => {
    authState.user = user("administrator");
    authState.status = "authenticated";
    renderGuard();

    expect(await screen.findByText("Protected content")).toBeInTheDocument();
    expect(replaceMock).not.toHaveBeenCalled();
  });
});
