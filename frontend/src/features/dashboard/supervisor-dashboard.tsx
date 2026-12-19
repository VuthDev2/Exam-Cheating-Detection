"use client";

import { useMemo } from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  ArrowRight,
  CalendarClock,
  ClipboardList,
  ClipboardCheck,
  Clock3,
  MessageSquareCheck,
  PlayCircle,
  RefreshCw,
} from "lucide-react";
import { PageHeader } from "@/components/ui/page-header";
import { Button } from "@/components/ui/button";
import { MetricCard } from "@/features/dashboard/metric-card";
import { StatusBadge } from "@/components/ui/status-badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { AlertMessage } from "@/components/feedback/alert-message";
import { EmptyState } from "@/components/feedback/empty-state";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime, shortId } from "@/lib/format";
import { examsApi, examSessionsApi } from "@/lib/api";
import { examSessionStatusLabel } from "@/features/exam-sessions/constants";
import type { ExamSessionStatus } from "@/types";

const RECENT_LIMIT = 5;

const SESSION_STATUS_TONE: Record<
  ExamSessionStatus,
  "info" | "warning" | "success" | "danger"
> = {
  scheduled: "info",
  running: "warning",
  finished: "success",
  cancelled: "danger",
};

export function SupervisorDashboard() {
  const queryClient = useQueryClient();

  const sessionsQuery = useQuery({
    queryKey: ["supervisor", "dashboard", "sessions"],
    queryFn: () => examSessionsApi.list({ limit: 100, offset: 0 }),
  });

  const examsQuery = useQuery({
    queryKey: ["supervisor", "dashboard", "exams"],
    queryFn: () => examsApi.list({ limit: 100, offset: 0 }),
  });

  const sessions = useMemo(
    () => sessionsQuery.data?.items ?? [],
    [sessionsQuery.data]
  );
  const totalSessions = sessionsQuery.data?.total ?? 0;
  const runningSessions = sessions.filter(
    (session) => session.status === "running"
  ).length;
  const scheduledSessions = sessions.filter(
    (session) => session.status === "scheduled"
  ).length;

  const recentSessions = useMemo(() => {
    return [...sessions]
      .sort((a, b) => b.scheduled_start.localeCompare(a.scheduled_start))
      .slice(0, RECENT_LIMIT);
  }, [sessions]);

  const examTitles = useMemo(() => {
    const map = new Map<string, string>();
    for (const exam of examsQuery.data?.items ?? []) {
      map.set(exam.id, exam.title);
    }
    return map;
  }, [examsQuery.data]);

  const refresh = () => {
    void queryClient.invalidateQueries({
      queryKey: ["supervisor", "dashboard"],
    });
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Dashboard"
        description="Welcome back. Stay on top of your assigned exams, session schedules, and review work."
        actions={
          <Button variant="secondary" onClick={refresh}>
            <RefreshCw className="mr-2 h-4 w-4" aria-hidden="true" />
            Refresh
          </Button>
        }
      />

      <section
        aria-label="Overview metrics"
        className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4"
      >
        <MetricCard
          label="Assigned exam sessions"
          value={totalSessions}
          loading={sessionsQuery.isLoading}
          error={sessionsQuery.isError}
          icon={CalendarClock}
          hint="Sessions available to supervise"
        />
        <MetricCard
          label="Running sessions"
          value={runningSessions}
          loading={sessionsQuery.isLoading}
          error={sessionsQuery.isError}
          icon={PlayCircle}
          hint="Sessions currently in progress"
        />
        <MetricCard
          label="Scheduled sessions"
          value={scheduledSessions}
          loading={sessionsQuery.isLoading}
          error={sessionsQuery.isError}
          icon={Clock3}
          hint="Sessions planned to start"
        />
        <MetricCard
          label="Exams you manage"
          value={examsQuery.data?.total ?? null}
          loading={examsQuery.isLoading}
          error={examsQuery.isError}
          icon={ClipboardCheck}
          hint="Exams within your scope"
        />
      </section>

      <div className="grid gap-5 xl:grid-cols-[1.6fr_1fr]">
        <Card>
          <CardHeader className="flex items-center justify-between gap-3">
            <div>
              <CardTitle>Recent assigned exam sessions</CardTitle>
              <p className="mt-1 text-sm text-secondary">
                Ordered by scheduled start time.
              </p>
            </div>
            <Button asChild variant="secondary" size="sm">
              <Link href="/supervisor/exams">View all</Link>
            </Button>
          </CardHeader>
          <CardContent className="px-0 pb-0 pt-0">
            {sessionsQuery.isLoading ? (
              <LoadingState label="Loading…" />
            ) : sessionsQuery.isError ? (
              <ErrorState
                message={getApiErrorMessage(sessionsQuery.error)}
                onRetry={() => void sessionsQuery.refetch()}
              />
            ) : recentSessions.length === 0 ? (
              <EmptyState
                icon={CalendarClock}
                title="No sessions assigned"
                description="No exam sessions are assigned to you."
              />
            ) : (
              <ul className="divide-y divide-border">
                {recentSessions.map((session) => (
                  <li
                    key={session.id}
                    className="flex flex-col gap-3 px-5 py-4 transition-colors hover:bg-slate-50/70 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="min-w-0 space-y-1">
                      <Link
                        href={`/supervisor/exams/${session.id}`}
                        className="block truncate text-sm font-medium text-foreground underline-offset-4 hover:text-primary hover:underline"
                      >
                        {examTitles.get(session.exam_id) ??
                          shortId(session.exam_id)}
                      </Link>
                      <p className="font-mono text-xs text-secondary">
                        Session {shortId(session.id)}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2.5">
                      <StatusBadge
                        tone={SESSION_STATUS_TONE[session.status] ?? "neutral"}
                      >
                        {examSessionStatusLabel(session.status)}
                      </StatusBadge>
                      <span className="text-xs text-secondary">
                        {formatDateTime(session.scheduled_start)}
                      </span>
                      <Button asChild variant="secondary" size="sm">
                        <Link href={`/supervisor/exams/${session.id}`}>
                          View
                        </Link>
                      </Button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <div className="space-y-5">
          <Card>
            <CardHeader>
              <CardTitle>Quick access</CardTitle>
              <p className="mt-1 text-sm text-secondary">
                Your main oversight tasks.
              </p>
            </CardHeader>
            <CardContent className="space-y-2.5">
              <Link
                href="/supervisor/exams"
                className="group flex items-center gap-3 rounded-lg border border-border px-4 py-3 transition-colors hover:border-primary/40 hover:bg-primary-soft/30"
              >
                <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary-soft text-primary">
                  <ClipboardList className="h-4 w-4" aria-hidden="true" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-medium text-foreground">
                    Assigned exams
                  </span>
                  <span className="block text-xs text-secondary">
                    Open your exam sessions
                  </span>
                </span>
                <ArrowRight
                  aria-hidden="true"
                  className="h-4 w-4 text-slate-400 transition-colors group-hover:text-primary"
                />
              </Link>
              <Link
                href="/supervisor/monitoring"
                className="group flex items-center gap-3 rounded-lg border border-border px-4 py-3 transition-colors hover:border-primary/40 hover:bg-primary-soft/30"
              >
                <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary-soft text-primary">
                  <Activity className="h-4 w-4" aria-hidden="true" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-medium text-foreground">
                    Monitoring
                  </span>
                  <span className="block text-xs text-secondary">
                    Inspect sessions and worker state
                  </span>
                </span>
                <ArrowRight
                  aria-hidden="true"
                  className="h-4 w-4 text-slate-400 transition-colors group-hover:text-primary"
                />
              </Link>
              <Link
                href="/supervisor/reviews"
                className="group flex items-center gap-3 rounded-lg border border-border px-4 py-3 transition-colors hover:border-primary/40 hover:bg-primary-soft/30"
              >
                <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary-soft text-primary">
                  <MessageSquareCheck className="h-4 w-4" aria-hidden="true" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-medium text-foreground">
                    Event review
                  </span>
                  <span className="block text-xs text-secondary">
                    Review observations and record decisions
                  </span>
                </span>
                <ArrowRight
                  aria-hidden="true"
                  className="h-4 w-4 text-slate-400 transition-colors group-hover:text-primary"
                />
              </Link>
            </CardContent>
          </Card>

          <AlertMessage title="Monitoring is grouped by exam session.">
            Open an assigned exam session to view its monitoring sessions and
            review observations. Monitoring events are observations for human
            review, not confirmed misconduct.
          </AlertMessage>
        </div>
      </div>
    </div>
  );
}

export { SupervisorDashboard as SupervisorDashboardPage };
export { SupervisorDashboard as Dashboard };
