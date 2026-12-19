"use client";

import Link from "next/link";
import { CalendarClock, MonitorCheck } from "lucide-react";
import { StatusBadge } from "@/components/ui/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { EmptyState } from "@/components/feedback/empty-state";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime, shortId } from "@/lib/format";
import type { ExamSessionStatus } from "@/types";
import {
  examSessionStatusLabel,
} from "@/features/exam-sessions/constants";
import {
  calibrationStatusBadgeVariant,
  calibrationStatusLabel,
  monitoringStatusBadgeVariant,
  monitoringStatusLabel,
} from "@/features/monitoring/constants";
import { useStudentExamSessions } from "@/features/exam-sessions/queries";
import { useStudentMonitoringSessions } from "@/features/monitoring/queries";

const SESSION_TONE: Record<
  ExamSessionStatus,
  "info" | "warning" | "success" | "danger"
> = {
  scheduled: "info",
  running: "warning",
  finished: "success",
  cancelled: "danger",
};

export function StudentHistory() {
  const sessionsQuery = useStudentExamSessions();
  const monitoringQuery = useStudentMonitoringSessions({ page: 1 });

  const sessions = sessionsQuery.data ?? [];
  const monitoringItems = monitoringQuery.data?.items ?? [];
  const monitoringTotal = monitoringQuery.data?.total ?? monitoringItems.length;

  return (
    <div className="space-y-6">
      <PageHeader
        title="History"
        description="Your assigned exam sessions and saved monitoring records."
      />

      <Card>
        <CardHeader>
          <CardTitle>Exam sessions</CardTitle>
          <p className="mt-1 text-sm text-secondary">
            Schedule and lifecycle status for your assigned sessions.
          </p>
        </CardHeader>
        <CardContent className="px-0 pb-0 pt-0">
          {sessionsQuery.isLoading ? (
            <LoadingState label="Loading exam sessions…" />
          ) : sessionsQuery.isError ? (
            <ErrorState
              message={getApiErrorMessage(sessionsQuery.error)}
              onRetry={() => void sessionsQuery.refetch()}
            />
          ) : sessions.length === 0 ? (
            <EmptyState
              icon={CalendarClock}
              title="No exam sessions"
              description="You have no exam session records yet."
            />
          ) : (
            <ul className="divide-y divide-border">
              {sessions.map((session) => (
                <li
                  key={session.id}
                  className="flex flex-col gap-3 px-5 py-4 transition-colors hover:bg-slate-50/70 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-sm font-medium text-foreground">
                        Exam session {shortId(session.id)}
                      </p>
                      <StatusBadge
                        tone={SESSION_TONE[session.status] ?? "neutral"}
                      >
                        {examSessionStatusLabel(session.status)}
                      </StatusBadge>
                    </div>
                    <p className="text-xs text-secondary">
                      {formatDateTime(session.scheduled_start)} –{" "}
                      {formatDateTime(session.scheduled_end)}
                    </p>
                  </div>
                  <Button asChild variant="secondary" size="sm">
                    <Link href={`/student/exams/${session.id}`}>
                      View details
                    </Link>
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Monitoring records</CardTitle>
          <p className="mt-1 text-sm text-secondary">
            Saved detection sessions. Lifecycle status, calibration, and worker
            state are shown separately.
          </p>
        </CardHeader>
        <CardContent className="px-0 pb-0 pt-0">
          {monitoringQuery.isLoading ? (
            <LoadingState label="Loading monitoring sessions…" />
          ) : monitoringQuery.isError ? (
            <ErrorState
              message={getApiErrorMessage(monitoringQuery.error)}
              onRetry={() => void monitoringQuery.refetch()}
            />
          ) : monitoringItems.length === 0 ? (
            <EmptyState
              icon={MonitorCheck}
              title="No monitoring sessions"
              description="You have no monitoring session records yet."
            />
          ) : (
            <>
              <ul className="divide-y divide-border">
                {monitoringItems.map((item) => (
                  <li
                    key={item.id}
                    className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="min-w-0 space-y-1.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="text-sm font-medium text-foreground">
                          Monitoring session {shortId(item.id)}
                        </p>
                        <StatusBadge
                          tone={monitoringStatusBadgeVariant(item.status)}
                        >
                          {monitoringStatusLabel(item.status)}
                        </StatusBadge>
                        <StatusBadge
                          tone={calibrationStatusBadgeVariant(
                            item.calibration_status
                          )}
                          dot={false}
                        >
                          Calibration:{" "}
                          {calibrationStatusLabel(item.calibration_status)}
                        </StatusBadge>
                      </div>
                      <p className="text-xs text-secondary">
                        {formatDateTime(item.started_at)} –{" "}
                        {formatDateTime(item.ended_at)}
                      </p>
                    </div>
                    <dl className="flex shrink-0 gap-5 text-xs">
                      <div>
                        <dt className="text-secondary">Worker availability</dt>
                        <dd className="mt-0.5 font-medium text-foreground">
                          {item.worker_available ? "Available" : "Unavailable"}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-secondary">Worker state</dt>
                        <dd className="mt-0.5 font-mono text-[11px] text-foreground">
                          {item.worker_state || "unknown"}
                        </dd>
                      </div>
                    </dl>
                  </li>
                ))}
              </ul>
              {monitoringTotal > monitoringItems.length && (
                <p className="border-t border-border px-5 py-3 text-xs text-secondary">
                  Showing the {monitoringItems.length} most recent monitoring
                  sessions of {monitoringTotal}.
                </p>
              )}
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export { StudentHistory as StudentHistoryPage };
