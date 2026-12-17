"use client";

import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime, shortId } from "@/lib/format";
import type { ExamSessionStatus } from "@/types";
import { examSessionStatusLabel } from "@/features/exam-sessions/constants";
import {
  EXAM_SESSION_STATUS_BADGE_VARIANT,
} from "@/features/exam-sessions/constants";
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
        description="Your assigned exam sessions and monitoring status."
      />

      <Card>
        <CardHeader>
          <CardTitle>My exam sessions</CardTitle>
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
            <p className="text-sm text-secondary">
              You have no assigned exam sessions.
            </p>
          ) : (
            <ul className="space-y-3">
              {sessions.map((session) => (
                <li
                  key={session.id}
                  className="flex flex-col gap-2 rounded-md border border-border p-3 sm:flex-row sm:items-center sm:justify-between"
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
        <CardContent>
          {monitoringQuery.isLoading ? (
            <LoadingState label="Loading monitoring sessions…" />
          ) : monitoringQuery.isError ? (
            <ErrorState
              message={getApiErrorMessage(monitoringQuery.error)}
              onRetry={() => void monitoringQuery.refetch()}
            />
          ) : monitoringItems.length === 0 ? (
            <p className="text-sm text-secondary">
              You have no monitoring sessions.
            </p>
          ) : (
            <ul className="space-y-3">
              {monitoringItems.map((item) => (
                <li
                  key={item.id}
                  className="flex flex-col gap-1 rounded-md border border-border p-3"
                >
                  <p className="text-sm font-medium text-foreground">
                    Monitoring session {shortId(item.id)}
                  </p>
                  <p className="text-xs text-secondary">
                    Status: {item.status} · Calibration:{" "}
                    {item.calibration_status}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      <div className="flex justify-end">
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
          Refresh
        </Button>
      </div>
    </div>
  );
}

export { StudentDashboard as StudentDashboardPage };
