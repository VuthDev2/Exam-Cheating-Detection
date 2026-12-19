"use client";

import Link from "next/link";
import { CalendarClock } from "lucide-react";
import { StatusBadge } from "@/components/ui/status-badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState } from "@/components/feedback/empty-state";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime, shortId } from "@/lib/format";
import type { ExamSessionStatus } from "@/types";
import {
  examSessionStatusLabel,
} from "@/features/exam-sessions/constants";
import { useStudentExamSessions } from "@/features/exam-sessions/queries";

const SESSION_TONE: Record<
  ExamSessionStatus,
  "info" | "warning" | "success" | "danger"
> = {
  scheduled: "info",
  running: "warning",
  finished: "success",
  cancelled: "danger",
};

const monthFormatter = new Intl.DateTimeFormat(undefined, { month: "short" });

function DateTile({ value }: { value: string }) {
  const date = new Date(value);
  const valid = !Number.isNaN(date.getTime());
  return (
    <div className="flex h-12 w-12 shrink-0 flex-col items-center justify-center rounded-lg border border-border bg-slate-50 text-center">
      <span className="text-[10px] font-semibold uppercase leading-3 text-secondary">
        {valid ? monthFormatter.format(date) : "—"}
      </span>
      <span className="text-base font-semibold leading-5 text-foreground">
        {valid ? date.getDate() : "—"}
      </span>
    </div>
  );
}

export function StudentSessions() {
  const query = useStudentExamSessions();
  const sessions = query.data ?? [];
  const activeCount = sessions.filter(
    (session) =>
      session.status === "running" || session.status === "scheduled"
  ).length;

  return (
    <div className="space-y-6">
      <PageHeader
        title="My exams"
        description="Exam sessions assigned to you, with schedule and status at a glance."
      />

      {query.isLoading ? (
        <Card>
          <LoadingState label="Loading exam sessions…" />
        </Card>
      ) : query.isError ? (
        <Card>
          <ErrorState
            message={getApiErrorMessage(query.error)}
            onRetry={() => void query.refetch()}
          />
        </Card>
      ) : sessions.length === 0 ? (
        <Card>
          <EmptyState
            icon={CalendarClock}
            title="No exam sessions assigned"
            description="When your institution assigns you to an exam session, it will appear here."
          />
        </Card>
      ) : (
        <>
          <p className="text-sm text-secondary">
            {sessions.length} assigned session{sessions.length === 1 ? "" : "s"}
            {activeCount > 0 ? ` · ${activeCount} active or upcoming` : ""}
          </p>
          <ul className="space-y-3">
            {sessions.map((session) => (
              <li key={session.id}>
                <Card className="p-4 sm:p-5">
                  <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
                    <div className="flex min-w-0 items-start gap-4">
                      <DateTile value={session.scheduled_start} />
                      <div className="min-w-0 space-y-1.5">
                        <div className="flex flex-wrap items-center gap-2">
                          <h2 className="text-[15px] font-semibold text-foreground">
                            Exam session {shortId(session.id)}
                          </h2>
                          <StatusBadge
                            tone={SESSION_TONE[session.status] ?? "neutral"}
                          >
                            {examSessionStatusLabel(session.status)}
                          </StatusBadge>
                        </div>
                        <p className="flex items-start gap-1.5 text-sm text-secondary">
                          <CalendarClock
                            className="mt-0.5 h-4 w-4 shrink-0"
                            aria-hidden="true"
                          />
                          <span>
                            {formatDateTime(session.scheduled_start)} –{" "}
                            {formatDateTime(session.scheduled_end)}
                          </span>
                        </p>
                        <p className="font-mono text-xs text-secondary">
                          {session.id}
                        </p>
                      </div>
                    </div>
                    <Button asChild className="shrink-0 sm:self-center">
                      <Link href={`/student/exams/${session.id}`}>
                        {session.status === "running"
                          ? "Open session"
                          : "View details"}
                      </Link>
                    </Button>
                  </div>
                </Card>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

export { StudentSessions as StudentExams };
export { StudentSessions as StudentExamSessions };
