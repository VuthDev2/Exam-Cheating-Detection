"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { QueryClientContext } from "@tanstack/react-query";
import {
  authApi,
  getAccessToken,
  setAccessToken,
  setUnauthorizedHandler,
} from "@/lib/api";
import type { AuthStatus, LoginRequest, User } from "@/types";

interface AuthContextValue {
  user: User | null;
  status: AuthStatus;
  loading: boolean;
  isAuthenticated: boolean;
  login: (payload: LoginRequest) => Promise<User>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useContext(QueryClientContext);
  const [user, setUser] = useState<User | null>(null);
  const [status, setStatus] = useState<AuthStatus>("unauthenticated");
  const [expiresAt, setExpiresAt] = useState<number | null>(null);
  const logoutPromiseRef = useRef<Promise<void> | null>(null);

  const clearSession = useCallback(
    (nextStatus: AuthStatus) => {
      setAccessToken(null);
      setUser(null);
      setExpiresAt(null);
      setStatus(nextStatus);
      // Remove protected data so a previous user's cache cannot remain.
      queryClient?.clear();
    },
    [queryClient]
  );

  // Any authenticated request that receives HTTP 401 ends the session.
  useEffect(() => {
    setUnauthorizedHandler(() => clearSession("expired"));
    return () => setUnauthorizedHandler(null);
  }, [clearSession]);

  // Expire the local session at the backend-provided expiry time.
  useEffect(() => {
    if (status !== "authenticated" || expiresAt === null) return;
    const delay = Math.max(0, expiresAt - Date.now());
    const timer = window.setTimeout(() => {
      clearSession("expired");
    }, delay);
    return () => window.clearTimeout(timer);
  }, [status, expiresAt, clearSession]);

  const login = useCallback(async (payload: LoginRequest) => {
    setStatus("authenticating");
    try {
      const result = await authApi.login(payload);
      setAccessToken(result.access_token);
      const profile = result.user ?? (await authApi.me());
      setUser(profile);
      setExpiresAt(Date.now() + result.expires_in * 1000);
      setStatus("authenticated");
      return profile;
    } catch (error) {
      setAccessToken(null);
      setUser(null);
      setExpiresAt(null);
      setStatus("unauthenticated");
      throw error;
    }
  }, []);

  const logout = useCallback(() => {
    if (logoutPromiseRef.current) {
      return logoutPromiseRef.current;
    }

    const promise = (async () => {
      const token = getAccessToken();
      if (token) {
        try {
          await authApi.logout();
        } catch {
          // Network, expired, and already-revoked sessions are handled
          // locally. The server state is not claimed as revoked when the
          // request fails.
        }
      }
      clearSession("unauthenticated");
    })();

    logoutPromiseRef.current = promise.finally(() => {
      logoutPromiseRef.current = null;
    });
    return logoutPromiseRef.current;
  }, [clearSession]);

  const value = useMemo(
    () => ({
      user,
      status,
      loading: status === "authenticating",
      isAuthenticated: status === "authenticated" && user !== null,
      login,
      logout,
    }),
    [user, status, login, logout]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return context;
}
