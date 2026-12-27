"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { getAccessToken } from "@/lib/api/client";

function getWebSocketUrl(): string {
  const apiBase =
    process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, "") || "/api/v1";
  if (apiBase.startsWith("http")) {
    return `${apiBase.replace(/^http/, "ws")}/ws`;
  }
  // Relative base: talk to the backend directly on its default port.
  if (typeof window === "undefined") return "";
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.hostname}:8000/api/v1/ws`;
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
    let closed = false;

    const connect = () => {
      const token = getAccessToken();
      if (!token) return;
      const url = `${getWebSocketUrl()}?token=${encodeURIComponent(token)}`;
      try {
        socket = new WebSocket(url);
        socketRef.current = socket;
      } catch {
        scheduleReconnect();
        return;
      }

      socket.onopen = () => {
        setConnected(true);
        for (const channel of channelsRef.current) {
          socket?.send(
            JSON.stringify({ action: "subscribe", channel })
          );
        }
      };

      socket.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data) as MonitoringSocketMessage;
          onMessageRef.current(data);
        } catch {
          // Ignore malformed messages.
        }
      };

      socket.onclose = () => {
        setConnected(false);
        if (socketRef.current === socket) {
          socketRef.current = null;
        }
        if (!closed) scheduleReconnect();
      };
      socket.onerror = () => {
        socket?.close();
      };
    };

    const scheduleReconnect = () => {
      if (closed) return;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      reconnectTimer = setTimeout(connect, 3000);
    };

    connect();

    return () => {
      closed = true;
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
