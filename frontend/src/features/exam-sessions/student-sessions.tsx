"use client";

import { useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { CalendarClock, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState } from "@/components/feedback/empty-state";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { getApiErrorMessage } from "@/lib/api/errors";
import type { ExamSession, ExamSessionStatus } from "@/types";
import {
  studentExamSessionsQueryKeys,
  useStudentExamContexts,
  useStudentExamSessions,
} from "@/features/exam-sessions/queries";
import {
  sortStudentSessions,
  studentSurfaceClass,
  StudentSessionRow,
} from "@/features/student/student-ui";

type Filter = "all" | ExamSessionStatus;

function SessionList({
  sessions,
  titleFor,
}: {
  sessions: ExamSession[];
  titleFor: (session: ExamSession) => string;
}) {
  return (
    <ul className={`${studentSurfaceClass} divide-y divide-border`}>
      {sessions.map((session) => (
        <StudentSessionRow
          key={session.id}
          session={session}
          examTitle={titleFor(session)}
        />
      ))}
    </ul>
  );
}

export function StudentSessions() {
  const queryClient = useQueryClient();
  const query = useStudentExamSessions();
  const [filter, setFilter] = useState<Filter>("all");

  const sessions = useMemo(
    () => sortStudentSessions(query.data ?? []),
    [query.data]
  );
  const sessionIds = useMemo(
    () => sessions.map((session) => session.id),
    [sessions]
  );
  const { contexts } = useStudentExamContexts(sessionIds);
  const titleFor = (session: ExamSession) =>
    contexts.get(session.id)?.exam.title?.trim() || "Exam session";

  const countFor = (status: ExamSessionStatus) =>
    sessions.filter((session) => session.status === status).length;

  const filters: Array<{ key: Filter; label: string; count: number }> = [
    { key: "all", label: "All", count: sessions.length },
    { key: "running", label: "Running", count: countFor("running") },
    { key: "scheduled", label: "Scheduled", count: countFor("scheduled") },
    { key: "finished", label: "Finished", count: countFor("finished") },
    { key: "cancelled", label: "Cancelled", count: countFor("cancelled") },
  ];

  const visibleSessions = sessions.filter((session) =>
    filter === "all" ? true : session.status === filter
  );
  const activeSessions = visibleSessions.filter(
    (session) => session.status === "running" || session.status === "scheduled"
  );
  const pastSessions = visibleSessions.filter(
    (session) => session.status === "finished" || session.status === "cancelled"
  );

  const refresh = () => {
    void queryClient.invalidateQueries({
      queryKey: studentExamSessionsQueryKeys.all,
    });
  };

  const isRefreshing = query.isFetching && !query.isLoading;

  return (
    <div className="space-y-7">
      <PageHeader
        title="My exams"
        description="Your assigned exam sessions, their schedule, and the next action."
        actions={
          <Button
            variant="secondary"
            size="sm"
            onClick={refresh}
            disabled={isRefreshing || query.isLoading}
            aria-label="Refresh my exams"
          >
            <RefreshCw
              className={`mr-2 h-4 w-4 ${isRefreshing ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            {isRefreshing ? "Refreshing…" : "Refresh"}
          </Button>
        }
      />

      {query.isLoading ? (
        <div className={studentSurfaceClass}>
          <LoadingState label="Loading your exams…" />
        </div>
      ) : query.isError ? (
        <div className={studentSurfaceClass}>
          <ErrorState
            message={getApiErrorMessage(query.error)}
            onRetry={() => void query.refetch()}
          />
        </div>
      ) : sessions.length === 0 ? (
        <div className={studentSurfaceClass}>
          <EmptyState
            icon={CalendarClock}
            title="No exams assigned yet"
            description="When your institution assigns you to an exam session, it will appear here."
          />
        </div>
      ) : (
        <div className="space-y-5">
          <div
            role="group"
            aria-label="Filter sessions by status"
            className="flex flex-wrap items-center gap-2"
          >
            {filters.map((item) => {
              const active = filter === item.key;
              return (
                <button
                  key={item.key}
                  type="button"
                  onClick={() => setFilter(item.key)}
                  aria-pressed={active}
                  className={
                    active
                      ? "inline-flex h-9 items-center gap-1.5 rounded-lg border border-primary bg-primary px-3.5 text-xs font-semibold text-white shadow-subtle transition-colors"
                      : "inline-flex h-9 items-center gap-1.5 rounded-lg border border-border bg-surface px-3.5 text-xs font-medium text-secondary transition-colors hover:border-border-strong hover:bg-background hover:text-foreground"
                  }
                >
                  {item.label}
                  <span
                    className={
                      active
                        ? "rounded-md bg-white/20 px-1.5 py-0.5 text-[11px] leading-none text-white"
                        : "rounded-md bg-accent px-1.5 py-0.5 text-[11px] leading-none text-secondary"
                    }
                  >
                    {item.count}
                  </span>
                </button>
              );
            })}
          </div>

          {visibleSessions.length === 0 ? (
            <div className={studentSurfaceClass}>
              <EmptyState
                icon={CalendarClock}
                title="No sessions in this view"
                description="Choose another filter to see your exam sessions."
                action={
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => setFilter("all")}
                  >
                    Show all sessions
                  </Button>
                }
              />
            </div>
          ) : filter === "all" ? (
            <div className="space-y-6">
              {activeSessions.length > 0 && (
                <section aria-labelledby="active-sessions-title" className="space-y-2.5">
                  <div className="flex items-baseline gap-2">
                    <h2
                      id="active-sessions-title"
                      className="text-section-title text-foreground"
                    >
                      Active and upcoming
                    </h2>
                    <span className="text-xs font-medium text-secondary">
                      {activeSessions.length}
                    </span>
                  </div>
                  <SessionList
                    sessions={activeSessions}
                    titleFor={titleFor}
                  />
                </section>
              )}
              {pastSessions.length > 0 && (
                <section aria-labelledby="past-sessions-title" className="space-y-2.5">
                  <div className="flex items-baseline gap-2">
                    <h2
                      id="past-sessions-title"
                      className="text-section-title text-foreground"
                    >
                      Completed and cancelled
                    </h2>
                    <span className="text-xs font-medium text-secondary">
                      {pastSessions.length}
                    </span>
                  </div>
                  <SessionList sessions={pastSessions} titleFor={titleFor} />
                </section>
              )}
            </div>
          ) : (
            <SessionList sessions={visibleSessions} titleFor={titleFor} />
          )}
        </div>
      )}
    </div>
  );
}

export { StudentSessions as StudentExams };
export { StudentSessions as StudentExamSessions };