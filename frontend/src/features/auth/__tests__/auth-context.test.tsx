import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import { AuthProvider, useAuth } from "@/features/auth/auth-context";
import { apiRequest, getAccessToken } from "@/lib/api";
import type { AuthStatus, User } from "@/types";

const adminUser: User = {
  id: "user-1",
  email: "admin@example.com",
  full_name: "Admin User",
  role: "administrator",
  status: "active",
};

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeLoginResponse(expiresIn = 3600) {
  return jsonResponse({
    access_token: "token-123",
    token_type: "bearer",
    expires_in: expiresIn,
    user: adminUser,
  });
}

function renderConsumer() {
  const holder: {
    current?: ReturnType<typeof useAuth>;
  } = {};

  function Consumer() {
    const auth = useAuth();
    holder.current = auth;
    return (
      <div>
        <span data-testid="status">{auth.status}</span>
        <span data-testid="email">{auth.user?.email ?? "none"}</span>
      </div>
    );
  }

  render(
    <AuthProvider>
      <Consumer />
    </AuthProvider>
  );

  return holder;
}

describe("AuthProvider", () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("starts unauthenticated and does not restore a session without backend support", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const holder = renderConsumer();

    expect(screen.getByTestId("status")).toHaveTextContent("unauthenticated");
    expect(screen.getByTestId("email")).toHaveTextContent("none");
    await waitFor(() => {
      expect(holder.current!.restoring).toBe(false);
    });
    expect(fetchMock).not.toHaveBeenCalled();
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });

  it("authenticates, keeps the token in memory and tab storage, and clears it on logout", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(makeLoginResponse()));
    const holder = renderConsumer();

    await act(async () => {
      await holder.current!.login({
        email: "admin@example.com",
        password: "password123",
      });
    });

    expect(holder.current!.status).toBe("authenticated");
    expect(holder.current!.user?.email).toBe("admin@example.com");
    expect(getAccessToken()).toBe("token-123");
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(1);

    await act(async () => {
      await holder.current!.logout();
    });

    expect(holder.current!.status).toBe("unauthenticated");
    expect(holder.current!.user).toBeNull();
    expect(getAccessToken()).toBeNull();
    expect(sessionStorage.length).toBe(0);
  });

  it("restores a saved tab session after reload", async () => {
    sessionStorage.setItem(
      "kit-exam.auth-session",
      JSON.stringify({ token: "token-123", expiresAt: Date.now() + 60_000 })
    );
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(adminUser));
    vi.stubGlobal("fetch", fetchMock);
    const holder = renderConsumer();

    await waitFor(() => {
      expect(holder.current!.status).toBe("authenticated");
    });
    expect(holder.current!.user?.email).toBe("admin@example.com");
    expect(getAccessToken()).toBe("token-123");
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/auth/me",
      expect.any(Object)
    );
  });

  it("starts unauthenticated and marks restoring while it checks a saved session", async () => {
    sessionStorage.setItem(
      "kit-exam.auth-session",
      JSON.stringify({ token: "token-123", expiresAt: Date.now() + 60_000 })
    );
    let resolveFetch: (response: Response) => void = () => {};
    vi.stubGlobal(
      "fetch",
      vi.fn(
        () =>
          new Promise<Response>((resolve) => {
            resolveFetch = resolve;
          })
      )
    );
    const holder = renderConsumer();

    expect(holder.current!.restoring).toBe(true);
    await waitFor(() => {
      expect(holder.current!.status).toBe("authenticating");
    });
    expect(holder.current!.restoring).toBe(true);

    await act(async () => {
      resolveFetch(jsonResponse(adminUser));
    });

    await waitFor(() => {
      expect(holder.current!.restoring).toBe(false);
    });
    expect(holder.current!.status).toBe("authenticated");
  });

  it("clears a saved tab session when the token is rejected", async () => {
    sessionStorage.setItem(
      "kit-exam.auth-session",
      JSON.stringify({ token: "token-123", expiresAt: Date.now() + 60_000 })
    );
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          { error: { code: "unauthorized", message: "Invalid or expired token." } },
          401
        )
      )
    );
    const holder = renderConsumer();

    await waitFor(() => {
      expect(holder.current!.status).toBe("unauthenticated");
    });
    expect(holder.current!.restoring).toBe(false);
    expect(holder.current!.user).toBeNull();
    expect(getAccessToken()).toBeNull();
    expect(sessionStorage.length).toBe(0);
  });

  it("marks the session expired when the access token expires", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(makeLoginResponse(60)));
    const holder = renderConsumer();

    await act(async () => {
      await holder.current!.login({
        email: "admin@example.com",
        password: "password123",
      });
    });
    expect(holder.current!.status).toBe("authenticated");

    act(() => {
      vi.advanceTimersByTime(60_000);
    });

    expect(holder.current!.status).toBe("expired");
    expect(holder.current!.user).toBeNull();
    expect(getAccessToken()).toBeNull();
  });

  it("marks the session expired after a 401 from an authenticated request", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(makeLoginResponse())
      .mockResolvedValueOnce(
        jsonResponse(
          { error: { code: "unauthorized", message: "Invalid or expired token." } },
          401
        )
      );
    vi.stubGlobal("fetch", fetchMock);
    const holder = renderConsumer();

    await act(async () => {
      await holder.current!.login({
        email: "admin@example.com",
        password: "password123",
      });
    });

    await act(async () => {
      await expect(apiRequest("/protected")).rejects.toThrow(
        "Invalid or expired token."
      );
    });

    expect(holder.current!.status).toBe("expired");
    expect(holder.current!.user).toBeNull();
    expect(getAccessToken()).toBeNull();
  });

  it("returns to unauthenticated on failed login", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          { error: { code: "unauthorized", message: "Invalid email or password." } },
          401
        )
      )
    );
    const holder = renderConsumer();

    await act(async () => {
      await expect(
        holder.current!.login({
          email: "admin@example.com",
          password: "wrong",
        })
      ).rejects.toThrow("Invalid email or password.");
    });

    expect(holder.current!.status).toBe("unauthenticated" satisfies AuthStatus);
    expect(holder.current!.user).toBeNull();
    expect(getAccessToken()).toBeNull();
  });

  it("sends logout to the backend with the bearer token", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(makeLoginResponse())
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);
    const holder = renderConsumer();

    await act(async () => {
      await holder.current!.login({
        email: "admin@example.com",
        password: "password123",
      });
    });

    await act(async () => {
      await holder.current!.logout();
    });

    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/v1/auth/logout",
      expect.objectContaining({
        method: "POST",
        headers: expect.any(Headers),
      })
    );
    const requestInit = fetchMock.mock.calls[1][1] as RequestInit;
    const headers = new Headers(requestInit.headers);
    expect(headers.get("Authorization")).toBe("Bearer token-123");
  });

  it("clears local state when logout cannot reach the server", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(makeLoginResponse())
      .mockRejectedValueOnce(new Error("network down"));
    vi.stubGlobal("fetch", fetchMock);
    const holder = renderConsumer();

    await act(async () => {
      await holder.current!.login({
        email: "admin@example.com",
        password: "password123",
      });
    });

    await act(async () => {
      await holder.current!.logout();
    });

    expect(holder.current!.status).toBe("unauthenticated");
    expect(holder.current!.user).toBeNull();
    expect(getAccessToken()).toBeNull();
  });

  it("clears local state when the logout token is already revoked", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(makeLoginResponse())
      .mockResolvedValueOnce(
        jsonResponse(
          { error: { code: "unauthorized", message: "Invalid or expired token." } },
          401
        )
      );
    vi.stubGlobal("fetch", fetchMock);
    const holder = renderConsumer();

    await act(async () => {
      await holder.current!.login({
        email: "admin@example.com",
        password: "password123",
      });
    });

    await act(async () => {
      await holder.current!.logout();
    });

    expect(holder.current!.status).toBe("unauthenticated");
    expect(getAccessToken()).toBeNull();
  });

  it("prevents duplicate logout requests", async () => {
    let resolveLogout: (value: Response) => void = () => {};
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(makeLoginResponse())
      .mockImplementationOnce(
        () =>
          new Promise<Response>((resolve) => {
            resolveLogout = resolve;
          })
      );
    vi.stubGlobal("fetch", fetchMock);
    const holder = renderConsumer();

    await act(async () => {
      await holder.current!.login({
        email: "admin@example.com",
        password: "password123",
      });
    });

    const first = holder.current!.logout();
    const second = holder.current!.logout();
    expect(fetchMock).toHaveBeenCalledTimes(2);

    await act(async () => {
      resolveLogout(new Response(null, { status: 204 }));
      await Promise.all([first, second]);
    });

    expect(holder.current!.status).toBe("unauthenticated");
    expect(getAccessToken()).toBeNull();
  });
});
