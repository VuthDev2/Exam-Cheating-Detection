"use client";

import { useMemo } from "react";
import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  CalendarClock,
  Camera,
  RefreshCw,
} from "lucide-react";
import { StatusBadge } from "@/components/ui/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState } from "@/components/feedback/empty-state";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime, shortId } from "@/lib/format";
import type { ExamSessionStatus } from "@/types";
import {
  examSessionStatusLabel,
  examSessionStatusTone,
} from "@/features/exam-sessions/constants";
import {
  studentExamSessionsQueryKeys,
  useStudentExamSessions,
} from "@/features/exam-sessions/queries";

const SESSION_PRIORITY: Record<ExamSessionStatus, number> = {
  running: 0,
  scheduled: 1,
  finished: 2,
  cancelled: 3,
};

const monthFormatter = new Intl.DateTimeFormat(undefined, { month: "short" });

function DateTile({ value }: { value: string }) {
  const date = new Date(value);
  const valid = !Number.isNaN(date.getTime());
  return (
    <div className="flex h-11 w-11 shrink-0 flex-col items-center justify-center rounded-lg border border-border bg-accent text-center">
      <span className="text-[11px] font-semibold uppercase leading-3 text-secondary">
        {valid ? monthFormatter.format(date) : "—"}
      </span>
      <span className="text-sm font-semibold leading-5 text-foreground">
        {valid ? date.getDate() : "—"}
      </span>
    </div>
  );
}

function nextStepCopy(status: ExamSessionStatus) {
  if (status === "running") {
    return "This session is running. Open it to join, start monitoring when you are ready, and submit when finished.";
  }
  if (status === "scheduled") {
    return "This session is scheduled. Open it to review the schedule and see which actions are available.";
  }
  return "This session has ended. Open it to review the saved session details.";
}

export function StudentDashboard() {
  const queryClient = useQueryClient();
  const sessionsQuery = useStudentExamSessions();

  const sessions = useMemo(
    () => sessionsQuery.data ?? [],
    [sessionsQuery.data]
  );

  const sortedSessions = useMemo(
    () =>
      [...sessions].sort((a, b) => {
        const priority =
          SESSION_PRIORITY[a.status] - SESSION_PRIORITY[b.status];
        if (priority !== 0) return priority;
        return a.scheduled_start.localeCompare(b.scheduled_start);
      }),
    [sessions]
  );
  const nextSession = sortedSessions[0];

  const refresh = () => {
    void queryClient.invalidateQueries({
      queryKey: studentExamSessionsQueryKeys.all,
    });
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Dashboard"
        description="Your upcoming exams and session schedule."
        actions={
          <Button
            variant="ghost"
            size="icon"
            onClick={refresh}
            aria-label="Refresh"
            title="Refresh"
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
          </Button>
        }
      />

      <Card className="border-l-4 border-l-primary">
        <CardContent className="p-5 sm:p-6">
          {sessionsQuery.isLoading ? (
            <LoadingState
              label="Loading your next step…"
              className="py-6"
            />
          ) : sessionsQuery.isError ? (
            <ErrorState
              message={getApiErrorMessage(sessionsQuery.error)}
              onRetry={() => void sessionsQuery.refetch()}
            />
          ) : !nextSession ? (
            <EmptyState
              icon={CalendarClock}
              title="No exam sessions assigned"
              description="When your institution assigns you to an exam session, it will appear here with clear next steps."
              className="py-6"
            />
          ) : (
            <div className="flex flex-col gap-5 md:flex-row md:items-center md:justify-between">
              <div className="min-w-0 space-y-2">
                <p className="text-xs font-semibold uppercase tracking-[0.12em] text-primary">
                  Your next step
                </p>
                <div className="flex flex-wrap items-center gap-2.5">
                  <h2 className="text-xl font-semibold tracking-tight text-foreground">
                    Your next exam session
                  </h2>
                  <StatusBadge
                    tone={examSessionStatusTone(nextSession.status)}
                  >
                    {examSessionStatusLabel(nextSession.status)}
                  </StatusBadge>
                </div>
                <p className="flex items-center gap-1.5 text-sm text-secondary">
                  <CalendarClock
                    className="h-4 w-4 shrink-0"
                    aria-hidden="true"
                  />
                  {formatDateTime(nextSession.scheduled_start)} –{" "}
                  {formatDateTime(nextSession.scheduled_end)}
                </p>
                <p className="max-w-2xl text-sm leading-6 text-secondary">
                  {nextStepCopy(nextSession.status)}
                </p>
              </div>
              <Button asChild size="lg" className="shrink-0">
                <Link href={`/student/exams/${nextSession.id}`}>
                  {nextSession.status === "running"
                    ? "Open session"
                    : "View session"}
                  <ArrowRight className="ml-2 h-4 w-4" aria-hidden="true" />
                </Link>
              </Button>
            </div>
          )}
        </CardContent>
      </Card>

      <div className="grid gap-6 xl:grid-cols-[1.65fr_1fr]">
        <Card>
          <CardHeader className="flex items-center justify-between gap-3">
            <div>
              <CardTitle>My exam sessions</CardTitle>
              <p className="mt-1 text-sm text-secondary">
                Active sessions are listed first.
              </p>
            </div>
            <Button asChild variant="secondary" size="sm">
              <Link href="/student/exams">View all</Link>
            </Button>
          </CardHeader>
          <CardContent className="px-0 pb-0 pt-0">
            {sessionsQuery.isLoading ? (
              <LoadingState label="Loading exam sessions…" />
            ) : sessionsQuery.isError ? (
              <ErrorState
                message={getApiErrorMessage(sessionsQuery.error)}
                onRetry={() => void sessionsQuery.refetch()}
              />
            ) : sortedSessions.length === 0 ? (
              <EmptyState
                icon={CalendarClock}
                title="No exam sessions"
                description="You have no assigned exam sessions."
              />
            ) : (
              <ul className="divide-y divide-border">
                {sortedSessions.map((session) => (
                  <li
                    key={session.id}
                    className="flex items-center justify-between gap-4 px-5 py-4 transition-colors hover:bg-accent/50"
                  >
                    <div className="flex min-w-0 items-center gap-3.5">
                      <DateTile value={session.scheduled_start} />
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <p className="text-sm font-medium text-foreground">
                            Exam session {shortId(session.id)}
                          </p>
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
                    <Button asChild variant="secondary" size="sm" className="shrink-0">
                      <Link href={`/student/exams/${session.id}`}>
                        {session.status === "running" ? "Open" : "View"}
                      </Link>
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <div>
          <Card>
            <CardHeader className="flex items-center gap-2.5">
              <Camera className="h-4 w-4 text-primary" aria-hidden="true" />
              <CardTitle>Before you start</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <ol className="space-y-3">
                {[
                  "Open your assigned exam session.",
                  "Join the session when you are ready.",
                  "Start monitoring and keep it running until you submit.",
                ].map((step, index) => (
                  <li key={step} className="flex gap-3 text-sm text-secondary">
                    <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-md border border-border bg-accent text-xs font-semibold text-foreground">
                      {index + 1}
                    </span>
                    <span className="leading-5">{step}</span>
                  </li>
                ))}
              </ol>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}

export { StudentDashboard as StudentDashboardPage };
