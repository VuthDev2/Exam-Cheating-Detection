"use client";

import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime, shortId } from "@/lib/format";
import type { ExamSessionStatus } from "@/types";
import {
  EXAM_SESSION_STATUS_BADGE_VARIANT,
  examSessionStatusLabel,
} from "@/features/exam-sessions/constants";
import { useStudentExamSessions } from "@/features/exam-sessions/queries";

export function StudentSessions() {
  const query = useStudentExamSessions();
  const sessions = query.data ?? [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="My exams"
        description="Exam sessions you are assigned to."
      />

      <Card>
        <CardContent className="space-y-4">
          {query.isLoading ? (
            <LoadingState label="Loading exam sessions…" />
          ) : query.isError ? (
            <ErrorState
              message={getApiErrorMessage(query.error)}
              onRetry={() => void query.refetch()}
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
                    <Link href={`/student/exams/${session.id}`}>View details</Link>
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export { StudentSessions as StudentExams };
export { StudentSessions as StudentExamSessions };
