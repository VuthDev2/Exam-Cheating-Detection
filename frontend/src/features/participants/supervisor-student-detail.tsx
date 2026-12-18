"use client";

import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { LoadingState } from "@/components/feedback/loading-state";
import { PageHeader } from "@/components/ui/page-header";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime, shortId } from "@/lib/format";
import { useExamSession } from "@/features/exam-sessions/queries";
import {
  EXAM_SESSION_STATUS_BADGE_VARIANT,
  examSessionStatusLabel,
} from "@/features/exam-sessions/constants";
import { useExam } from "@/features/exams/queries";
import { useParticipants } from "@/features/participants/queries";
import {
  PARTICIPANT_STATUS_BADGE_VARIANT,
  participantStatusLabel,
} from "@/features/participants/constants";
import {
  calibrationStatusBadgeVariant,
  calibrationStatusLabel,
  monitoringStatusBadgeVariant,
  monitoringStatusLabel,
} from "@/features/monitoring/constants";
import { useMonitoringSessionOptions } from "@/features/monitoring/queries";

export function SupervisorStudentDetail({
  studentId,
  examSessionId,
}: {
  studentId: string;
  examSessionId?: string;
}) {
  const participantsQuery = useParticipants(examSessionId);
  const examSessionQuery = useExamSession(examSessionId);
  const exam = useExam(examSessionQuery.data?.exam_id);
  const monitoringOptions = useMonitoringSessionOptions(examSessionId);

  const backHref = examSessionId
    ? `/supervisor/sessions/${examSessionId}`
    : "/supervisor/monitoring";

  const backButton = (
    <Button asChild variant="secondary" size="sm">
      <Link href={backHref}>
        <ArrowLeft className="mr-2 h-4 w-4" />
        {examSessionId ? "Back to exam session" : "Back to monitoring"}
      </Link>
    </Button>
  );

  if (!examSessionId) {
    return (
      <div className="space-y-6">
        <PageHeader
          title="Student details"
          description="Participant details for a supervised exam session."
        />
        <Card>
          <CardContent>
            <EmptyState
              title="Select a student from a session"
              description="Open a student from a monitoring session or event review to load participant details."
              action={
                <Button asChild variant="secondary" size="sm">
                  <Link href="/supervisor/monitoring">
                    Open live monitoring
                  </Link>
                </Button>
              }
            />
          </CardContent>
        </Card>
      </div>
    );
  }

  if (participantsQuery.isLoading) {
    return (
      <div className="space-y-4">
        {backButton}
        <LoadingState label="Loading student details…" />
      </div>
    );
  }

  if (participantsQuery.isError) {
    return (
      <div className="space-y-4">
        {backButton}
        <ErrorState
          message={getApiErrorMessage(participantsQuery.error)}
          onRetry={() => void participantsQuery.refetch()}
        />
      </div>
    );
  }

  const participant = (participantsQuery.data ?? []).find(
    (item) => item.student_id === studentId
  );

  if (!participant) {
    return (
      <div className="space-y-4">
        {backButton}
        <Card>
          <CardContent>
            <EmptyState
              title="Student not found in this exam session"
              description="The student is not assigned to the selected exam session, or the record is no longer available."
            />
          </CardContent>
        </Card>
      </div>
    );
  }

  const studentName =
    participant.student_name ?? `Student ${shortId(participant.student_id)}`;
  const studentMonitoring = (monitoringOptions.data?.items ?? []).filter(
    (item) => item.participant_id === participant.id
  );

  return (
    <div className="space-y-6">
      <div>{backButton}</div>

      <PageHeader
        title={studentName}
        description="Participant details and monitoring sessions in this exam session."
      />

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Student</CardTitle>
            <CardDescription>
              Participant record for the managed exam session.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <dl className="grid gap-x-6 gap-y-4 sm:grid-cols-2">
              <div className="sm:col-span-2">
                <dt className="text-sm text-secondary">Name</dt>
                <dd className="mt-1 text-sm font-medium text-foreground">
                  {studentName}
                </dd>
              </div>
              <div className="sm:col-span-2">
                <dt className="text-sm text-secondary">Student ID</dt>
                <dd className="mt-1 break-all font-mono text-xs text-foreground">
                  {participant.student_id}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Join status</dt>
                <dd className="mt-1">
                  <Badge
                    variant={
                      PARTICIPANT_STATUS_BADGE_VARIANT[
                        participant.join_status
                      ] ?? "default"
                    }
                  >
                    {participantStatusLabel(participant.join_status)}
                  </Badge>
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Participant ID</dt>
                <dd className="mt-1 break-all font-mono text-xs text-foreground">
                  {participant.id}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Joined at</dt>
                <dd className="mt-1 text-sm text-foreground">
                  {formatDateTime(participant.joined_at)}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Submitted at</dt>
                <dd className="mt-1 text-sm text-foreground">
                  {formatDateTime(participant.submitted_at)}
                </dd>
              </div>
            </dl>
            <p className="text-xs text-secondary">
              Supervisors see participant records for managed exam sessions.
              Account settings are managed by administrators.
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Exam session</CardTitle>
            <CardDescription>
              The session where this participant is assigned.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {examSessionQuery.isLoading ? (
              <LoadingState label="Loading exam session…" />
            ) : examSessionQuery.isError || !examSessionQuery.data ? (
              <ErrorState
                message={
                  examSessionQuery.isError
                    ? getApiErrorMessage(examSessionQuery.error)
                    : "Exam session not found."
                }
                onRetry={() => void examSessionQuery.refetch()}
              />
            ) : (
              <dl className="grid gap-x-6 gap-y-4 sm:grid-cols-2">
                <div className="sm:col-span-2">
                  <dt className="text-sm text-secondary">Exam</dt>
                  <dd className="mt-1 text-sm font-medium text-foreground">
                    {exam.isLoading
                      ? "Loading…"
                      : exam.data?.title ??
                        shortId(examSessionQuery.data.exam_id)}
                  </dd>
                </div>
                <div>
                  <dt className="text-sm text-secondary">Session status</dt>
                  <dd className="mt-1">
                    <Badge
                      variant={
                        EXAM_SESSION_STATUS_BADGE_VARIANT[
                          examSessionQuery.data.status
                        ] ?? "default"
                      }
                    >
                      {examSessionStatusLabel(examSessionQuery.data.status)}
                    </Badge>
                  </dd>
                </div>
                <div>
                  <dt className="text-sm text-secondary">Session ID</dt>
                  <dd className="mt-1 break-all font-mono text-xs text-foreground">
                    {examSessionQuery.data.id}
                  </dd>
                </div>
                <div>
                  <dt className="text-sm text-secondary">Scheduled start</dt>
                  <dd className="mt-1 text-sm text-foreground">
                    {formatDateTime(examSessionQuery.data.scheduled_start)}
                  </dd>
                </div>
                <div>
                  <dt className="text-sm text-secondary">Scheduled end</dt>
                  <dd className="mt-1 text-sm text-foreground">
                    {formatDateTime(examSessionQuery.data.scheduled_end)}
                  </dd>
                </div>
              </dl>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Monitoring sessions</CardTitle>
          <CardDescription>
            Monitoring sessions recorded for this student in this exam session.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {monitoringOptions.isLoading ? (
            <LoadingState label="Loading monitoring sessions…" />
          ) : monitoringOptions.isError ? (
            <ErrorState
              message={getApiErrorMessage(monitoringOptions.error)}
              onRetry={() => void monitoringOptions.refetch()}
            />
          ) : studentMonitoring.length === 0 ? (
            <EmptyState
              title="No monitoring sessions"
              description="The backend returned no monitoring sessions for this student in this exam session."
            />
          ) : (
            <div className="divide-y divide-border">
              {studentMonitoring.map((item) => (
                <div
                  key={item.id}
                  className="flex flex-col gap-3 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="space-y-1">
                    <p className="font-mono text-xs text-foreground">
                      {shortId(item.id)}
                    </p>
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge
                        variant={monitoringStatusBadgeVariant(item.status)}
                      >
                        {monitoringStatusLabel(item.status)}
                      </Badge>
                      <Badge
                        variant={calibrationStatusBadgeVariant(
                          item.calibration_status
                        )}
                      >
                        {calibrationStatusLabel(item.calibration_status)}
                      </Badge>
                      <span className="text-xs text-secondary">
                        {item.worker_available &&
                        item.worker_state === "running"
                          ? "Worker running"
                          : "Worker unavailable"}
                      </span>
                    </div>
                    <p className="text-xs text-secondary">
                      {formatDateTime(item.started_at)} –{" "}
                      {formatDateTime(item.ended_at)}
                    </p>
                  </div>
                  <Button asChild variant="secondary" size="sm">
                    <Link
                      href={`/supervisor/monitoring/${item.id}?exam_session_id=${examSessionId}`}
                    >
                      Open monitoring
                    </Link>
                  </Button>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
