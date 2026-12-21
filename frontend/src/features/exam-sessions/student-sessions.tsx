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
import {
  examSessionStatusLabel,
  examSessionStatusTone,
} from "@/features/exam-sessions/constants";
import { useStudentExamSessions } from "@/features/exam-sessions/queries";

const monthFormatter = new Intl.DateTimeFormat(undefined, { month: "short" });

function DateTile({ value }: { value: string }) {
  const date = new Date(value);
  const valid = !Number.isNaN(date.getTime());
  return (
    <div className="flex h-12 w-12 shrink-0 flex-col items-center justify-center rounded-lg border border-border bg-accent text-center">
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
        <Card>
          <ul className="divide-y divide-border">
            {sessions.map((session) => (
              <li
                key={session.id}
                className="flex flex-col gap-4 px-5 py-4 transition-colors hover:bg-accent/50 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="flex min-w-0 items-center gap-4">
                  <DateTile value={session.scheduled_start} />
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-sm font-semibold text-foreground">
                        Exam session {shortId(session.id)}
                      </h2>
                      <StatusBadge
                        tone={examSessionStatusTone(session.status)}
                      >
                        {examSessionStatusLabel(session.status)}
                      </StatusBadge>
                    </div>
                    <p className="text-xs text-secondary">
                      {formatDateTime(session.scheduled_start)} –{" "}
                      {formatDateTime(session.scheduled_end)}
                    </p>
                  </div>
                </div>
                <Button
                  asChild
                  variant={
                    session.status === "running" ? "primary" : "secondary"
                  }
                  size="sm"
                  className="shrink-0 sm:self-center"
                >
                  <Link href={`/student/exams/${session.id}`}>
                    {session.status === "running"
                      ? "Open session"
                      : "View session"}
                  </Link>
                </Button>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}

export { StudentSessions as StudentExams };
export { StudentSessions as StudentExamSessions };
