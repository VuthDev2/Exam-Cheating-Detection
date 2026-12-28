"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { getAccessToken } from "@/lib/api/client";

const HEARTBEAT_INTERVAL_MS = 25_000;
const BASE_RECONNECT_MS = 1_000;
const MAX_RECONNECT_MS = 30_000;

export function getWebSocketUrl(): string {
  const explicitWs = process.env.NEXT_PUBLIC_WS_URL?.replace(/\/$/, "");
  if (explicitWs) {
    return explicitWs;
  }
  const apiBase =
    process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, "") || "/api/v1";
  if (apiBase.startsWith("http")) {
    return `${apiBase.replace(/^http/, "ws")}/ws`;
  }
  if (typeof window === "undefined") return "";
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  // In local Next.js dev (port 3000), Next.js rewrites do not upgrade
  // WebSockets reliably, so connect directly to the local API port.
  if (
    window.location.port === "3000" &&
    (window.location.hostname === "localhost" ||
      window.location.hostname === "127.0.0.1")
  ) {
    return `${protocol}//${window.location.hostname}:8000${apiBase}/ws`;
  }
  return `${protocol}//${window.location.host}${apiBase}/ws`;
}

export interface MonitoringSocketMessage {
  type: string;
  [key: string]: unknown;
}

export function useMonitoringSocket(
  channels: string[],
  onMessage: (message: MonitoringSocketMessage) => void
) {
  const onMessageRef = useRef(onMessage);
  const channelsRef = useRef(channels);
  const socketRef = useRef<WebSocket | null>(null);
  const [connected, setConnected] = useState(false);
  const channelKey = channels.join("\u0000");

  useEffect(() => {
    onMessageRef.current = onMessage;
    channelsRef.current = channels;
  });

  useEffect(() => {
    if (channelsRef.current.length === 0) {
      setConnected(false);
      return;
    }

    let socket: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let heartbeatTimer: ReturnType<typeof setInterval> | null = null;
    let reconnectAttempt = 0;
    let closed = false;

    const clearHeartbeat = () => {
      if (heartbeatTimer) {
        clearInterval(heartbeatTimer);
        heartbeatTimer = null;
      }
    };

    const subscribeAll = () => {
      for (const channel of channelsRef.current) {
        socket?.send(JSON.stringify({ action: "subscribe", channel }));
      }
    };

    const startHeartbeat = () => {
      clearHeartbeat();
      heartbeatTimer = setInterval(() => {
        if (socket && socket.readyState === WebSocket.OPEN) {
          socket.send(JSON.stringify({ action: "ping" }));
        }
      }, HEARTBEAT_INTERVAL_MS);
    };

    const connect = () => {
      const token = getAccessToken();
      if (!token) return;
      const url = getWebSocketUrl();
      if (!url) return;
      try {
        socket = new WebSocket(url);
        socketRef.current = socket;
      } catch {
        scheduleReconnect();
        return;
      }

      socket.onopen = () => {
        reconnectAttempt = 0;
        // Authenticate via first message rather than URL query string
        // so tokens do not leak into proxy or server access logs.
        socket?.send(JSON.stringify({ action: "auth", token }));
      };

      socket.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data) as MonitoringSocketMessage;
          if (data.type === "authenticated") {
            setConnected(true);
            subscribeAll();
            startHeartbeat();
            return;
          }
          onMessageRef.current(data);
        } catch {
          // Ignore malformed messages.
        }
      };

      socket.onclose = (event) => {
        clearHeartbeat();
        setConnected(false);
        if (socketRef.current === socket) {
          socketRef.current = null;
        }
        // Do not spin-reconnect when the server explicitly rejected auth.
        if (!closed && event.code !== 4401) {
          scheduleReconnect();
        }
      };

      socket.onerror = () => {
        socket?.close();
      };
    };

    const scheduleReconnect = () => {
      if (closed) return;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      const exponential = Math.min(
        MAX_RECONNECT_MS,
        BASE_RECONNECT_MS * 2 ** reconnectAttempt
      );
      const jitter = Math.floor(Math.random() * 500);
      reconnectAttempt += 1;
      reconnectTimer = setTimeout(connect, exponential + jitter);
    };

    connect();

    return () => {
      closed = true;
      clearHeartbeat();
      setConnected(false);
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (socket && socket.readyState === WebSocket.OPEN) {
        for (const channel of channelsRef.current) {
          try {
            socket.send(
              JSON.stringify({ action: "unsubscribe", channel })
            );
          } catch {
            // Ignore.
          }
        }
      }
      socket?.close();
      if (socketRef.current === socket) {
        socketRef.current = null;
      }
    };
  }, [channelKey]);

  const sendMessage = useCallback((payload: Record<string, unknown>) => {
    const ws = socketRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) return false;
    ws.send(JSON.stringify(payload));
    return true;
  }, []);

  return { sendMessage, connected };
}
