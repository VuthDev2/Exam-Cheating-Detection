"use client";

import { useMemo } from "react";
import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { PageHeader } from "@/components/ui/page-header";
import { Button } from "@/components/ui/button";
import { MetricCard } from "@/features/dashboard/metric-card";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime, shortId } from "@/lib/format";
import { examsApi, examSessionsApi } from "@/lib/api";
import { useQuery } from "@tanstack/react-query";
import {
  EXAM_SESSION_STATUS_BADGE_VARIANT,
  examSessionStatusLabel,
} from "@/features/exam-sessions/constants";

const RECENT_LIMIT = 5;

export function SupervisorDashboard() {
  const queryClient = useQueryClient();

  const sessionsQuery = useQuery({
    queryKey: ["supervisor", "dashboard", "sessions"],
    queryFn: () => examSessionsApi.list({ limit: 100, offset: 0 }),
  });

  const examsQuery = useQuery({
    queryKey: ["supervisor", "dashboard", "exams"],
    queryFn: () => examsApi.list({ limit: 1, offset: 0 }),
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
      .sort((a, b) =>
        b.scheduled_start.localeCompare(a.scheduled_start)
      )
      .slice(0, RECENT_LIMIT);
  }, [sessions]);

  const examTitles = useMemo(() => {
    // Titles are not present in exam session responses. Keep IDs short.
    return new Map<string, string>();
  }, []);

  const refresh = () => {
    void queryClient.invalidateQueries({
      queryKey: ["supervisor", "dashboard"],
    });
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Dashboard"
        description="Assigned examinations, sessions, and monitoring status."
        actions={
          <Button variant="secondary" size="sm" onClick={refresh}>
            <RefreshCw className="mr-2 h-3.5 w-3.5" />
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
        />
        <MetricCard
          label="Running sessions"
          value={runningSessions}
          loading={sessionsQuery.isLoading}
          error={sessionsQuery.isError}
        />
        <MetricCard
          label="Scheduled sessions"
          value={scheduledSessions}
          loading={sessionsQuery.isLoading}
          error={sessionsQuery.isError}
        />
        <MetricCard
          label="Exams you manage"
          value={examsQuery.data?.total ?? null}
          loading={examsQuery.isLoading}
          error={examsQuery.isError}
        />
      </section>

      <p className="text-xs text-secondary">
        Monitoring sessions are available per exam session. Open an assigned
        exam session to inspect its monitoring sessions and review events.
        Global monitoring totals are not provided by the backend.
      </p>

      <Card>
        <CardHeader>
          <CardTitle>Recent assigned exam sessions</CardTitle>
        </CardHeader>
        <CardContent>
          {sessionsQuery.isLoading ? (
            <p className="text-sm text-secondary">Loading…</p>
          ) : sessionsQuery.isError ? (
            <p role="alert" className="text-sm text-danger">
              {getApiErrorMessage(sessionsQuery.error)}
            </p>
          ) : recentSessions.length === 0 ? (
            <p className="text-sm text-secondary">
              No exam sessions are assigned to you.
            </p>
          ) : (
            <div className="divide-y divide-border">
              {recentSessions.map((session) => (
                <div
                  key={session.id}
                  className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="space-y-1">
                    <p className="text-sm font-medium text-foreground">
                      {examTitles.get(session.exam_id) ??
                        shortId(session.exam_id)}
                    </p>
                    <p className="font-mono text-xs text-secondary">
                      {shortId(session.id)}
                    </p>
                  </div>
                  <div className="flex items-center gap-3">
                    <Badge
                      variant={
                        EXAM_SESSION_STATUS_BADGE_VARIANT[session.status] ??
                        "default"
                      }
                    >
                      {examSessionStatusLabel(session.status)}
                    </Badge>
                    <span className="text-xs text-secondary">
                      {formatDateTime(session.scheduled_start)}
                    </span>
                    <Button asChild variant="secondary" size="sm">
                      <Link href={`/supervisor/exams/${session.id}`}>
                        View
                      </Link>
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Monitoring and review</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm text-secondary">
          <p>
            Live video and real-time updates are not connected. The backend
            provides no video stream and no WebSocket.
          </p>
          <p>
            Use Monitoring to inspect persisted monitoring sessions and worker
            availability. Use Reviews to review persisted automated
            observations and submit human decisions.
          </p>
        </CardContent>
      </Card>
    </div>
  );
}

export { SupervisorDashboard as SupervisorDashboardPage };
export { SupervisorDashboard as Dashboard };
