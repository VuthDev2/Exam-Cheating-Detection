"use client";

import { useMemo } from "react";
import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  CalendarClock,
  CalendarDays,
  CheckCircle2,
  Clock3,
  ListChecks,
  RefreshCw,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { getApiErrorMessage } from "@/lib/api/errors";
import { useAuth } from "@/features/auth/auth-context";
import type { ExamSession, ExamSessionStatus } from "@/types";
import { examSessionStatusLabel } from "@/features/exam-sessions/constants";
import {
  studentExamSessionsQueryKeys,
  useStudentExamContexts,
  useStudentExamSessions,
} from "@/features/exam-sessions/queries";
import {
  formatScheduleRange,
  relativeSessionTiming,
  SessionDateTile,
  SessionStatusBadge,
  sortStudentSessions,
  studentSurfaceClass,
  StudentSessionRow,
} from "@/features/student/student-ui";

const LIST_LIMIT = 5;

function nextStepCopy(status: ExamSessionStatus) {
  if (status === "running") {
    return "This exam is running now. Join, turn on monitoring, and submit when you finish.";
  }
  if (status === "scheduled") {
    return "You can read the monitoring notice now. Joining and monitoring open when the exam starts.";
  }
  return "This session has ended. Open it to review the saved session details.";
}

function DashboardSkeleton() {
  return (
    <div
      role="status"
      aria-label="Loading your dashboard"
      className="space-y-6"
    >
      <div className="h-16 w-72 max-w-full animate-pulse rounded-lg bg-border/50" />
      <div className="h-40 animate-pulse rounded-xl border border-border/70 bg-surface" />
      <div className="h-16 animate-pulse rounded-xl border border-border/70 bg-surface" />
      <div className="h-48 animate-pulse rounded-xl border border-border/70 bg-surface" />
      <span className="sr-only">Loading your dashboard…</span>
    </div>
  );
}

export function StudentDashboard() {
  const queryClient = useQueryClient();
  const { user } = useAuth();
  const sessionsQuery = useStudentExamSessions();

  const sessions = useMemo(
    () => sessionsQuery.data ?? [],
    [sessionsQuery.data]
  );
  const sortedSessions = useMemo(
    () => sortStudentSessions(sessions),
    [sessions]
  );
  const sessionIds = useMemo(
    () => sortedSessions.map((session) => session.id),
    [sortedSessions]
  );
  const { contexts } = useStudentExamContexts(sessionIds);

  const titleFor = (session: ExamSession) =>
    contexts.get(session.id)?.exam.title?.trim() || "Exam session";

  const nextSession = sortedSessions.find(
    (session) => session.status === "running" || session.status === "scheduled"
  );
  const latestPastSession = sortedSessions.find(
    (session) => session.status === "finished" || session.status === "cancelled"
  );


  const featuredId = nextSession?.id ?? null;
  const visibleSessions = sortedSessions
    .filter((session) => session.id !== featuredId)
    .slice(0, LIST_LIMIT);

  const runningCount = sessions.filter((s) => s.status === "running").length;
  const scheduledCount = sessions.filter((s) => s.status === "scheduled").length;
  const completedCount = sessions.filter(
    (s) => s.status === "finished" || s.status === "cancelled"
  ).length;

  const refresh = () => {
    void queryClient.invalidateQueries({
      queryKey: studentExamSessionsQueryKeys.all,
    });
  };

  const isRefreshing = sessionsQuery.isFetching && !sessionsQuery.isLoading;
  const nextTiming = nextSession
    ? relativeSessionTiming(nextSession)
    : null;
  const firstName = user?.full_name?.trim().split(/\s+/)[0] || "there";

  return (
    <div className="space-y-8">
      <header className="flex flex-col gap-5 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0">
          <p className="text-overline uppercase text-primary">
            Dashboard
          </p>
          <h1 className="mt-1.5 break-words text-page-title text-foreground">
            Welcome back, {firstName}
          </h1>
          <p className="mt-1.5 max-w-xl text-sm leading-6 text-secondary">
            Your next exam, its current status, and what to do next.
          </p>
        </div>
        <Button
          variant="secondary"
          size="sm"
          onClick={refresh}
          disabled={isRefreshing || sessionsQuery.isLoading}
          aria-label="Refresh dashboard"
          className="w-fit shrink-0"
        >
          <RefreshCw
            className={`mr-2 h-4 w-4 ${isRefreshing ? "animate-spin" : ""}`}
            aria-hidden="true"
          />
          {isRefreshing ? "Refreshing…" : "Refresh"}
        </Button>
      </header>

      {sessionsQuery.isLoading ? (
        <DashboardSkeleton />
      ) : sessionsQuery.isError ? (
        <div className={studentSurfaceClass}>
          <ErrorState
            message={getApiErrorMessage(sessionsQuery.error)}
            onRetry={() => void sessionsQuery.refetch()}
          />
        </div>
      ) : sessions.length === 0 ? (
        <div className={studentSurfaceClass}>
          <EmptyState
            icon={CalendarClock}
            title="No exams assigned yet"
            description="When your institution assigns you to an exam session, it will appear here with clear next steps."
          />
        </div>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <Link
              href="/student/exams"
              className={`${studentSurfaceClass} group flex items-center justify-between px-5 py-4 transition-colors hover:border-primary/40 hover:bg-primary-soft/20`}
            >
              <div>
                <p className="text-xs font-medium text-secondary">Active now</p>
                <p className="mt-1 text-2xl font-semibold tabular-nums text-foreground">
                  {runningCount}
                </p>
              </div>
              <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-primary-soft text-primary">
                <Clock3 className="h-5 w-5" aria-hidden="true" />
              </span>
            </Link>
            <Link
              href="/student/exams"
              className={`${studentSurfaceClass} group flex items-center justify-between px-5 py-4 transition-colors hover:border-primary/40 hover:bg-primary-soft/20`}
            >
              <div>
                <p className="text-xs font-medium text-secondary">Upcoming</p>
                <p className="mt-1 text-2xl font-semibold tabular-nums text-foreground">
                  {scheduledCount}
                </p>
              </div>
              <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-accent text-foreground">
                <CalendarDays className="h-5 w-5" aria-hidden="true" />
              </span>
            </Link>
            <Link
              href="/student/history"
              className={`${studentSurfaceClass} group flex items-center justify-between px-5 py-4 transition-colors hover:border-primary/40 hover:bg-primary-soft/20`}
            >
              <div>
                <p className="text-xs font-medium text-secondary">Past sessions</p>
                <p className="mt-1 text-2xl font-semibold tabular-nums text-foreground">
                  {completedCount}
                </p>
              </div>
              <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-success/10 text-success">
                <CheckCircle2 className="h-5 w-5" aria-hidden="true" />
              </span>
            </Link>
          </div>

          {nextSession ? (
            <section
              aria-labelledby="next-exam-title"
              className={`${studentSurfaceClass} relative overflow-hidden bg-gradient-to-br from-primary-soft/40 via-surface to-surface`}
            >
              <div className="absolute inset-y-0 left-0 w-1 bg-primary" aria-hidden="true" />
              <div className="flex flex-col gap-6 p-6 pl-7 sm:p-7 sm:pl-8 lg:flex-row lg:items-center lg:justify-between lg:gap-8">
                <div className="flex min-w-0 flex-col gap-4 sm:flex-row sm:items-start">
                  <SessionDateTile
                    value={nextSession.scheduled_start}
                    emphasis
                    className="h-16 w-16"
                  />
                  <div className="min-w-0 space-y-2.5">
                    <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
                      <p className="text-xs font-semibold uppercase tracking-[0.08em] text-primary">
                        {nextSession.status === "running"
                          ? "Active exam now"
                          : "Next exam"}
                      </p>
                      <SessionStatusBadge status={nextSession.status} />
                    </div>
                    <h2
                      id="next-exam-title"
                      className="break-words text-xl font-semibold leading-7 tracking-[-0.02em] text-foreground sm:text-2xl"
                    >
                      {titleFor(nextSession)}
                    </h2>
                    <p className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-sm text-secondary">
                      <span className="inline-flex items-start gap-1.5">
                        <CalendarDays
                          className="mt-0.5 h-4 w-4 shrink-0"
                          aria-hidden="true"
                        />
                        <span>
                          {formatScheduleRange(
                            nextSession.scheduled_start,
                            nextSession.scheduled_end
                          )}
                        </span>
                      </span>
                      {nextTiming && (
                        <span className="inline-flex items-center gap-1 font-medium text-primary">
                          <Clock3
                            className="h-3.5 w-3.5 shrink-0"
                            aria-hidden="true"
                          />
                          {nextTiming}
                        </span>
                      )}
                    </p>
                    <p className="max-w-xl text-sm leading-6 text-secondary">
                      {nextStepCopy(nextSession.status)}
                    </p>
                  </div>
                </div>
                <div className="flex shrink-0 flex-col gap-2 sm:flex-row lg:flex-col">
                  <Button asChild size="md" className="w-full sm:w-auto">
                    <Link
                      href={`/student/exams/${nextSession.id}`}
                      aria-label={`${nextSession.status === "running" ? "Open session" : "View session"} for ${titleFor(nextSession)}`}
                    >
                      {nextSession.status === "running"
                        ? "Open session"
                        : "View session"}
                      <ArrowRight
                        className="ml-2 h-4 w-4"
                        aria-hidden="true"
                      />
                    </Link>
                  </Button>
                </div>
              </div>
            </section>
          ) : latestPastSession ? (
            <section
              aria-labelledby="no-upcoming-title"
              className={`${studentSurfaceClass} relative overflow-hidden`}
            >
              <div className="absolute inset-y-0 left-0 w-1 bg-secondary/40" aria-hidden="true" />
              <div className="flex flex-col gap-4 p-6 pl-7 sm:flex-row sm:items-center sm:justify-between sm:gap-6 sm:pl-8">
                <div className="min-w-0">
                  <p className="text-xs font-semibold uppercase tracking-[0.08em] text-secondary">
                    No upcoming exams
                  </p>
                  <h2
                    id="no-upcoming-title"
                    className="mt-1 text-lg font-semibold tracking-[-0.01em] text-foreground"
                  >
                    Your next exam will appear here
                  </h2>
                  <p className="mt-1.5 max-w-xl text-sm leading-6 text-secondary">
                    Your most recent session,{" "}
                    <span className="font-medium text-foreground">
                      {titleFor(latestPastSession)}
                    </span>
                    , is{" "}
                    {examSessionStatusLabel(
                      latestPastSession.status
                    ).toLowerCase()}
                    .
                  </p>
                </div>
                <div className="flex shrink-0 flex-col gap-2 sm:flex-row">
                  <Button asChild variant="secondary" size="md">
                    <Link href={`/student/exams/${latestPastSession.id}`}>
                      View last session
                    </Link>
                  </Button>
                  <Button asChild variant="ghost" size="md">
                    <Link href="/student/history">Open history</Link>
                  </Button>
                </div>
              </div>
            </section>
          ) : null}


          {visibleSessions.length > 0 && (
            <section aria-labelledby="schedule-title" className="space-y-3">
              <div className="flex flex-wrap items-end justify-between gap-2">
                <div className="min-w-0">
                  <h2
                    id="schedule-title"
                    className="text-section-title text-foreground"
                  >
                    {nextSession ? "Upcoming and active sessions" : "Recent sessions"}
                  </h2>
                  <p className="mt-0.5 text-sm text-secondary">
                    {nextSession
                      ? "Sessions you still need to take, listed by date."
                      : "Finished and cancelled sessions from your schedule."}
                  </p>
                </div>
                <Button asChild variant="ghost" size="sm">
                  <Link href="/student/exams">
                    View all
                    <ArrowRight
                      className="ml-1 h-4 w-4"
                      aria-hidden="true"
                    />
                  </Link>
                </Button>
              </div>
              <ul
                className={`${studentSurfaceClass} divide-y divide-border`}
              >
                {visibleSessions.map((session) => (
                  <StudentSessionRow
                    key={session.id}
                    session={session}
                    examTitle={titleFor(session)}
                  />
                ))}
              </ul>
            </section>
          )}

          <section
            aria-labelledby="how-it-works-title"
            className={`${studentSurfaceClass} p-5 sm:p-6`}
          >
            <div className="flex items-center gap-2">
              <ListChecks className="h-4 w-4 text-primary" aria-hidden="true" />
              <h2
                id="how-it-works-title"
                className="text-section-title text-foreground"
              >
                How an exam session works
              </h2>
            </div>
            <p className="mt-1 text-sm text-secondary">
              Follow these four steps in order when your exam session starts.
            </p>
            <ol className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {[
                {
                  step: "1",
                  title: "Acknowledge notice",
                  detail: "Read and confirm the monitoring notice.",
                },
                {
                  step: "2",
                  title: "Join session",
                  detail: "Click Join exam session when the exam starts.",
                },
                {
                  step: "3",
                  title: "Start monitoring",
                  detail: "Turn on your camera and complete the camera check.",
                },
                {
                  step: "4",
                  title: "Take & submit",
                  detail: "Answer your questions and submit before time ends.",
                },
              ].map((item) => (
                <li
                  key={item.step}
                  className="rounded-lg border border-border/80 bg-background/60 p-3.5"
                >
                  <div className="flex items-center gap-2">
                    <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary-soft text-xs font-semibold text-primary">
                      {item.step}
                    </span>
                    <span className="text-[13px] font-semibold text-foreground">
                      {item.title}
                    </span>
                  </div>
                  <p className="mt-1.5 text-xs leading-5 text-secondary">
                    {item.detail}
                  </p>
                </li>
              ))}
            </ol>
          </section>
        </>
      )}
    </div>
  );
}

export { StudentDashboard as StudentDashboardPage };