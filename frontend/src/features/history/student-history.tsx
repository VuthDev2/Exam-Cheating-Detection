"use client";

import Link from "next/link";
import { Badge } from "@/components/ui/badge";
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
  EXAM_SESSION_STATUS_BADGE_VARIANT,
  examSessionStatusLabel,
} from "@/features/exam-sessions/constants";
import {
  calibrationStatusLabel,
  monitoringStatusBadgeVariant,
  monitoringStatusLabel,
} from "@/features/monitoring/constants";
import { useStudentExamSessions } from "@/features/exam-sessions/queries";
import { useStudentMonitoringSessions } from "@/features/monitoring/queries";

export function StudentHistory() {
  const sessionsQuery = useStudentExamSessions();
  const monitoringQuery = useStudentMonitoringSessions({ page: 1 });

  const sessions = sessionsQuery.data ?? [];
  const monitoringItems = monitoringQuery.data?.items ?? [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="History"
        description="Your exam and monitoring session records."
      />

      <Card>
        <CardHeader>
          <CardTitle>Exam sessions</CardTitle>
        </CardHeader>
        <CardContent>
          {sessionsQuery.isLoading ? (
            <LoadingState label="Loading exam sessions…" />
          ) : sessionsQuery.isError ? (
            <ErrorState
              message={getApiErrorMessage(sessionsQuery.error)}
              onRetry={() => void sessionsQuery.refetch()}
            />
          ) : sessions.length === 0 ? (
            <EmptyState
              title="No exam sessions"
              description="No exam session records."
            />
          ) : (
            <ul className="space-y-3">
              {sessions.map((session) => (
                <li
                  key={session.id}
                  className="flex flex-col gap-3 rounded-lg border border-border p-4 transition-colors hover:bg-slate-50/60 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="space-y-1">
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
                    <Link href={`/student/exams/${session.id}`}>View details</Link>
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Monitoring sessions</CardTitle>
        </CardHeader>
        <CardContent>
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
              description="No monitoring session records."
            />
          ) : (
            <ul className="space-y-3">
              {monitoringItems.map((item) => (
                <li
                  key={item.id}
                  className="flex flex-col gap-1 rounded-lg border border-border p-4 transition-colors hover:bg-slate-50/60"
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
                  <p className="text-xs text-secondary">
                    {formatDateTime(item.started_at)} –{" "}
                    {formatDateTime(item.ended_at)}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export { StudentHistory as StudentHistoryPage };
