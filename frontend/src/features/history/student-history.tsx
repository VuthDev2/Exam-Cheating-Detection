"use client";

import { useMemo } from "react";
import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { Clock3, History, MonitorCheck, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { StatusBadge } from "@/components/ui/status-badge";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { EmptyState } from "@/components/feedback/empty-state";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime } from "@/lib/format";
import type { ExamSession } from "@/types";
import {
  studentExamSessionsQueryKeys,
  useStudentExamContexts,
  useStudentExamSessions,
  useStudentParticipations,
} from "@/features/exam-sessions/queries";
import { useStudentMonitoringSessions } from "@/features/monitoring/queries";
import {
  SessionDateTile,
  studentCameraCheckLabel,
  studentCameraCheckTone,
  studentMonitoringLabel,
  studentMonitoringTone,
  studentSurfaceClass,
  StudentSessionRow,
} from "@/features/student/student-ui";

function historyDate(
  session: ExamSession,
  submittedAt?: string | null
): number {
  const value =
    submittedAt ?? session.ended_at ?? session.started_at ?? session.scheduled_start;
  const time = new Date(value).getTime();
  return Number.isNaN(time) ? 0 : time;
}

export function StudentHistory() {
  const queryClient = useQueryClient();
  const sessionsQuery = useStudentExamSessions();
  const monitoringQuery = useStudentMonitoringSessions({ page: 1 });

  const sessions = useMemo(
    () => sessionsQuery.data ?? [],
    [sessionsQuery.data]
  );
  const sessionIds = useMemo(
    () => sessions.map((session) => session.id),
    [sessions]
  );
  const { contexts } = useStudentExamContexts(sessionIds);
  const { participations, isLoading: participationsLoading } =
    useStudentParticipations(sessionIds);

  const joinStatusFor = (sessionId: string) =>
    contexts.get(sessionId)?.participation.join_status ??
    participations.get(sessionId)?.join_status;
  const submittedAtFor = (sessionId: string) =>
    contexts.get(sessionId)?.participation.submitted_at ??
    participations.get(sessionId)?.submitted_at ??
    null;

  const historySessions = useMemo(() => {
    return sessions
      .filter((session) => {
        if (
          session.status === "finished" ||
          session.status === "cancelled"
        ) {
          return true;
        }
        const joinStatus = joinStatusFor(session.id);
        return joinStatus === "joined" || joinStatus === "submitted";
      })
      .sort(
        (a, b) =>
          historyDate(b, submittedAtFor(b.id)) -
          historyDate(a, submittedAtFor(a.id))
      );
    // joinStatusFor and submittedAtFor only read contexts and participations.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessions, contexts, participations]);

  const monitoringItems = monitoringQuery.data?.items ?? [];
  const monitoringTotal =
    monitoringQuery.data?.total ?? monitoringItems.length;

  const refresh = () => {
    void queryClient.invalidateQueries({
      queryKey: studentExamSessionsQueryKeys.all,
    });
    void queryClient.invalidateQueries({
      queryKey: ["student", "monitoring"],
    });
  };

  const isRefreshing =
    (sessionsQuery.isFetching && !sessionsQuery.isLoading) ||
    (monitoringQuery.isFetching && !monitoringQuery.isLoading);

  return (
    <div className="space-y-8">
      <PageHeader
        title="History"
        description="Past exam sessions and your saved monitoring records."
        actions={
          <Button
            variant="secondary"
            size="sm"
            onClick={refresh}
            disabled={isRefreshing}
            aria-label="Refresh history"
          >
            <RefreshCw
              className={`mr-2 h-4 w-4 ${isRefreshing ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            {isRefreshing ? "Refreshing…" : "Refresh"}
          </Button>
        }
      />

      <section aria-labelledby="history-title" className="space-y-3">
        <div className="min-w-0">
          <h2 id="history-title" className="text-section-title text-foreground">
            Exam session history
          </h2>
          <p className="mt-0.5 text-sm text-secondary">
            Finished, cancelled, and past sessions you took part in.
          </p>
        </div>
        <div className={studentSurfaceClass}>
          {sessionsQuery.isLoading ||
          (participationsLoading && sessions.length > 0) ? (
            <LoadingState label="Loading your history…" />
          ) : sessionsQuery.isError ? (
            <ErrorState
              message={getApiErrorMessage(sessionsQuery.error)}
              onRetry={() => void sessionsQuery.refetch()}
            />
          ) : historySessions.length === 0 ? (
            <EmptyState
              icon={History}
              title="No past sessions yet"
              description="Sessions appear here after you submit, finish, or when they are cancelled."
              action={
                <Button asChild variant="secondary" size="sm">
                  <Link href="/student/exams">Go to My exams</Link>
                </Button>
              }
            />
          ) : (
            <>
              <ul className="divide-y divide-border/70">
                {historySessions.map((session) => (
                  <StudentSessionRow
                    key={session.id}
                    session={session}
                    examTitle={contexts.get(session.id)?.exam.title}
                    showTiming={false}
                    submittedAt={submittedAtFor(session.id)}
                  />
                ))}
              </ul>
              <p className="border-t border-border bg-background/60 px-5 py-3 text-xs leading-5 text-secondary sm:px-6">
                Published grades and score breakdowns are available in{" "}
                <Link
                  href="/student/results"
                  className="font-medium text-primary hover:underline"
                >
                  My results
                </Link>
                .
              </p>
            </>
          )}
        </div>
      </section>

      <section aria-labelledby="monitoring-title" className="space-y-2.5">
        <div className="min-w-0">
          <h2
            id="monitoring-title"
            className="text-section-title text-foreground"
          >
            Monitoring records
          </h2>
          <p className="mt-0.5 text-sm text-secondary">
            Saved camera and monitoring records from your sessions.
          </p>
        </div>
        <div className={studentSurfaceClass}>
          {monitoringQuery.isLoading ? (
            <LoadingState label="Loading monitoring records…" />
          ) : monitoringQuery.isError ? (
            <ErrorState
              message={getApiErrorMessage(monitoringQuery.error)}
              onRetry={() => void monitoringQuery.refetch()}
            />
          ) : monitoringItems.length === 0 ? (
            <EmptyState
              icon={MonitorCheck}
              title="No monitoring records yet"
              description="Your saved monitoring records will appear here after a session starts monitoring."
            />
          ) : (
            <>
              <ul className="divide-y divide-border/70">
                {monitoringItems.map((item) => {
                  const started = formatDateTime(
                    item.started_at ?? item.ended_at
                  );
                  const ended = item.ended_at
                    ? formatDateTime(item.ended_at)
                    : null;
                  return (
                    <li
                      key={item.id}
                      className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center sm:justify-between sm:gap-6 sm:px-6"
                    >
                      <div className="flex min-w-0 items-start gap-4">
                        <SessionDateTile
                          value={item.started_at ?? item.ended_at ?? ""}
                        />
                        <div className="min-w-0 space-y-1.5">
                          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
                            <h3 className="text-sm font-semibold leading-5 text-foreground">
                              Monitoring record
                            </h3>
                            <StatusBadge
                              tone={studentMonitoringTone(item.status)}
                            >
                              {studentMonitoringLabel(item.status)}
                            </StatusBadge>
                          </div>
                          <p className="flex flex-wrap items-start gap-x-1.5 text-xs leading-5 text-secondary">
                            <Clock3
                              className="mt-0.5 h-3.5 w-3.5 shrink-0"
                              aria-hidden="true"
                            />
                            <span>
                              {started}
                              {ended ? ` – ${ended}` : ""}
                            </span>
                          </p>
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-xs text-secondary">
                              Camera check
                            </span>
                            <StatusBadge
                              tone={studentCameraCheckTone(
                                item.calibration_status
                              )}
                              dot={false}
                            >
                              {studentCameraCheckLabel(
                                item.calibration_status
                              )}
                            </StatusBadge>
                          </div>
                        </div>
                      </div>
                    </li>
                  );
                })}
              </ul>
              {monitoringTotal > monitoringItems.length && (
                <p className="border-t border-border px-5 py-3 text-xs text-secondary sm:px-6">
                  Showing the {monitoringItems.length} most recent monitoring
                  records of {monitoringTotal}.
                </p>
              )}
            </>
          )}
        </div>
      </section>
    </div>
  );
}

export { StudentHistory as StudentHistoryPage };