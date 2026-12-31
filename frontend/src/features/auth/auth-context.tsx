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
  restoring: boolean;
  loading: boolean;
  isAuthenticated: boolean;
  login: (payload: LoginRequest) => Promise<User>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

const SESSION_STORAGE_KEY = "kit-exam.auth-session";

interface StoredSession {
  token: string;
  expiresAt: number;
}

function readStoredSession(): StoredSession | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(SESSION_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<StoredSession>;
    if (typeof parsed.token !== "string" || !parsed.token) return null;
    if (
      typeof parsed.expiresAt !== "number" ||
      parsed.expiresAt <= Date.now()
    ) {
      window.sessionStorage.removeItem(SESSION_STORAGE_KEY);
      return null;
    }
    return { token: parsed.token, expiresAt: parsed.expiresAt };
  } catch {
    return null;
  }
}

function writeStoredSession(session: StoredSession) {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.setItem(
      SESSION_STORAGE_KEY,
      JSON.stringify(session)
    );
  } catch {
    // Storage can be unavailable; the session still lives in memory.
  }
}

function clearStoredSession() {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.removeItem(SESSION_STORAGE_KEY);
  } catch {
    // Ignore unavailable storage.
  }
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useContext(QueryClientContext);
  const [user, setUser] = useState<User | null>(null);
  // Start as unauthenticated on the server and on the first client render so
  // the markup matches during hydration. The effect below then restores any
  // saved browser-tab session.
  const [status, setStatus] = useState<AuthStatus>("unauthenticated");
  const [restoring, setRestoring] = useState(true);
  const [expiresAt, setExpiresAt] = useState<number | null>(null);
  const logoutPromiseRef = useRef<Promise<void> | null>(null);

  const clearSession = useCallback(
    (nextStatus: AuthStatus) => {
      setAccessToken(null);
      clearStoredSession();
      setUser(null);
      setExpiresAt(null);
      setStatus(nextStatus);
      // Remove protected data so a previous user's cache cannot remain.
      queryClient?.clear();
    },
    [queryClient]
  );

  // Restore a saved browser-tab session after a page reload.
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      // Wait one microtask so hydration sees the initial unauthenticated state.
      await Promise.resolve();
      if (cancelled) return;
      const stored = readStoredSession();
      if (!stored) {
        setRestoring(false);
        return;
      }
      setAccessToken(stored.token);
      setStatus("authenticating");
      try {
        const profile = await authApi.me();
        if (cancelled) return;
        setUser(profile);
        setExpiresAt(stored.expiresAt);
        setStatus("authenticated");
      } catch {
        if (cancelled) return;
        setAccessToken(null);
        clearStoredSession();
        setUser(null);
        setExpiresAt(null);
        setStatus("unauthenticated");
      } finally {
        if (!cancelled) setRestoring(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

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
      const expiry = Date.now() + result.expires_in * 1000;
      writeStoredSession({ token: result.access_token, expiresAt: expiry });
      setUser(profile);
      setExpiresAt(expiry);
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
      restoring,
      loading: status === "authenticating",
      isAuthenticated: status === "authenticated" && user !== null,
      login,
      logout,
    }),
    [user, status, restoring, login, logout]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useOptionalAuth() {
  return useContext(AuthContext);
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return context;
}
