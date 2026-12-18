"use client";

import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Camera, RefreshCw } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState } from "@/components/feedback/empty-state";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { MetricCard } from "@/features/dashboard/metric-card";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime, shortId } from "@/lib/format";
import type { ExamSessionStatus } from "@/types";
import { examSessionStatusLabel } from "@/features/exam-sessions/constants";
import {
  EXAM_SESSION_STATUS_BADGE_VARIANT,
} from "@/features/exam-sessions/constants";
import {
  calibrationStatusLabel,
  monitoringStatusBadgeVariant,
  monitoringStatusLabel,
} from "@/features/monitoring/constants";
import {
  studentExamSessionsQueryKeys,
  useStudentExamSessions,
} from "@/features/exam-sessions/queries";
import {
  studentMonitoringQueryKeys,
  useStudentMonitoringSessions,
} from "@/features/monitoring/queries";

export function StudentDashboard() {
  const queryClient = useQueryClient();
  const sessionsQuery = useStudentExamSessions();
  const monitoringQuery = useStudentMonitoringSessions({ page: 1 });

  const sessions = sessionsQuery.data ?? [];
  const monitoringItems = monitoringQuery.data?.items ?? [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Student dashboard"
        description="Your assigned exam sessions and camera detection status."
        actions={
          <Button
            variant="secondary"
            size="sm"
            onClick={() => {
              void queryClient.invalidateQueries({
                queryKey: studentExamSessionsQueryKeys.all,
              });
              void queryClient.invalidateQueries({
                queryKey: studentMonitoringQueryKeys.all,
              });
            }}
          >
            <RefreshCw className="mr-2 h-3.5 w-3.5" />
            Refresh
          </Button>
        }
      />

      <section
        aria-label="Overview metrics"
        className="grid gap-4 sm:grid-cols-2"
      >
        <MetricCard
          label="Assigned exam sessions"
          value={sessionsQuery.data ? sessions.length : null}
          loading={sessionsQuery.isLoading}
          error={sessionsQuery.isError}
        />
        <MetricCard
          label="Monitoring sessions"
          value={
            monitoringQuery.data
              ? (monitoringQuery.data.total ?? monitoringItems.length)
              : null
          }
          loading={monitoringQuery.isLoading}
          error={monitoringQuery.isError}
        />
      </section>

      <Card>
        <CardHeader className="flex items-center gap-3">
          <Camera className="h-5 w-5 text-primary" />
          <CardTitle>Camera & detection</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm text-secondary">
          <p>
            Your camera is used to detect possible cheating during an
            exam. To turn it on:
          </p>
          <ol className="list-decimal space-y-1 pl-5">
            <li>Join an assigned exam session.</li>
            <li>Open the session and click &quot;Start monitoring&quot;.</li>
            <li>Keep the camera running until you submit or stop.</li>
          </ol>
          <p className="text-xs">
            Detection runs on the monitoring worker; only persisted
            status is shown here.
          </p>
        </CardContent>
      </Card>

      <div className="grid gap-5 xl:grid-cols-2">
        <Card>
          <CardHeader className="flex items-center justify-between gap-3">
            <CardTitle>My exam sessions</CardTitle>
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
            ) : sessions.length === 0 ? (
              <EmptyState
                icon={CalendarClock}
                title="No exam sessions"
                description="You have no assigned exam sessions."
              />
            ) : (
              <ul className="divide-y divide-border">
                {sessions.map((session) => (
                  <li
                    key={session.id}
                    className="flex flex-col gap-3 px-5 py-4 transition-colors hover:bg-slate-50/60 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="min-w-0 space-y-1">
                      <p className="text-sm font-medium text-foreground">
                        Exam session {shortId(session.id)}
                      </p>
                      <p className="text-xs text-secondary">
                        {formatDateTime(session.scheduled_start)} –{" "}
                        {formatDateTime(session.scheduled_end)}
                      </p>
                      <Badge
                        variant={
                          EXAM_SESSION_STATUS_BADGE_VARIANT[session.status as ExamSessionStatus] ??
                          "default"
                        }
                      >
                        {examSessionStatusLabel(session.status)}
                      </Badge>
                    </div>
                    <Button asChild variant="secondary" size="sm">
                      <Link href={`/student/exams/${session.id}`}>View</Link>
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>My monitoring sessions</CardTitle>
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
                title="No monitoring sessions"
                description="You have no monitoring sessions."
              />
            ) : (
              <ul className="divide-y divide-border">
                {monitoringItems.map((item) => (
                  <li
                    key={item.id}
                    className="space-y-1.5 px-5 py-4 transition-colors hover:bg-slate-50/60"
                  >
                    <p className="text-sm font-medium text-foreground">
                      Monitoring session {shortId(item.id)}
                    </p>
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant={monitoringStatusBadgeVariant(item.status)}>
                        {monitoringStatusLabel(item.status)}
                      </Badge>
                      <span className="text-xs text-secondary">
                        Calibration: {calibrationStatusLabel(item.calibration_status)}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

export { StudentDashboard as StudentDashboardPage };
