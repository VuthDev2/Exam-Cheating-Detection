"use client";

import { useState } from "react";
import { MessageSquare, Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { StatusBadge } from "@/components/ui/status-badge";
import { useOptionalAuth } from "@/features/auth/auth-context";
import { useMonitoringSocket } from "@/hooks/use-monitoring-socket";
import { formatDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";

export interface SessionChatMessage {
  id: string;
  sender_id: string;
  sender_name: string;
  sender_role: string;
  text: string;
  sent_at: string;
}

export function SessionChatPanel({
  channel,
  title = "Session chat",
  subtitle = "Private two-way messages between student and supervisor.",
  className,
}: {
  channel: string;
  title?: string;
  subtitle?: string;
  className?: string;
}) {
  const auth = useOptionalAuth();
  const user = auth?.user ?? null;
  const [messages, setMessages] = useState<SessionChatMessage[]>([]);
  const [draft, setDraft] = useState("");

  const { sendMessage, connected } = useMonitoringSocket([channel], (msg) => {
    if (msg.type !== "chat_message" || msg.channel !== channel) return;
    const text = typeof msg.text === "string" ? msg.text : "";
    if (!text) return;
    const sentAt =
      typeof msg.sent_at === "string" ? msg.sent_at : new Date().toISOString();
    setMessages((prev) => [
      ...prev,
      {
        id: `${sentAt}-${prev.length}`,
        sender_id: typeof msg.sender_id === "string" ? msg.sender_id : "",
        sender_name:
          typeof msg.sender_name === "string" ? msg.sender_name : "User",
        sender_role:
          typeof msg.sender_role === "string" ? msg.sender_role : "",
        text,
        sent_at: sentAt,
      },
    ]);
  });

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    const trimmed = draft.trim();
    if (!trimmed) return;
    const ok = sendMessage({
      action: "chat_message",
      channel,
      text: trimmed,
    });
    if (ok) {
      setDraft("");
    }
  };

  return (
    <section
      aria-label={title}
      className={cn(
        "min-w-0 overflow-hidden rounded-xl border border-border bg-surface shadow-subtle",
        className
      )}
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-5 py-4 sm:px-6">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <MessageSquare
              className="h-4 w-4 text-primary"
              aria-hidden="true"
            />
            <h2 className="text-section-title text-foreground">{title}</h2>
          </div>
          <p className="mt-0.5 text-description text-secondary">{subtitle}</p>
        </div>
        <StatusBadge tone={connected ? "success" : "neutral"}>
          {connected ? "Live" : "Connecting"}
        </StatusBadge>
      </div>

      <div className="space-y-4 p-5 sm:p-6">
        <div className="max-h-64 space-y-2.5 overflow-y-auto rounded-lg bg-background/70 p-3.5 ring-1 ring-inset ring-border/60">
          {messages.length === 0 ? (
            <p className="py-6 text-center text-xs text-secondary">
              No messages yet. Send a message below to communicate in real time.
            </p>
          ) : (
            messages.map((item) => {
              const mine = user?.id && item.sender_id === user.id;
              return (
                <div
                  key={item.id}
                  className={cn(
                    "flex flex-col gap-1",
                    mine ? "items-end" : "items-start"
                  )}
                >
                  <span className="text-[11px] text-secondary">
                    {mine ? "You" : item.sender_name} ·{" "}
                    {formatDateTime(item.sent_at)}
                  </span>
                  <div
                    className={cn(
                      "max-w-[85%] rounded-lg px-3 py-2 text-sm leading-5",
                      mine
                        ? "bg-primary text-white"
                        : "border border-border bg-surface text-foreground"
                    )}
                  >
                    {item.text}
                  </div>
                </div>
              );
            })
          )}
        </div>

        <form onSubmit={handleSubmit} className="flex items-center gap-2">
          <Input
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder={
              connected ? "Type a message…" : "Connecting to live chat…"
            }
            disabled={!connected}
            aria-label="Chat message"
            maxLength={1000}
          />
          <Button
            type="submit"
            size="md"
            disabled={!connected || draft.trim().length === 0}
          >
            <Send className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            Send
          </Button>
        </form>
      </div>
    </section>
  );
}
