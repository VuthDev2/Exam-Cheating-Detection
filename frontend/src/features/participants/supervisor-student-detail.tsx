"use client";

import Link from "next/link";
import { ArrowLeft, CalendarClock, MonitorCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { DetailItem, DetailList } from "@/components/ui/detail-list";
import { StatusBadge } from "@/components/ui/status-badge";
import { AlertMessage } from "@/components/feedback/alert-message";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { LoadingState } from "@/components/feedback/loading-state";
import { PageHeader } from "@/components/ui/page-header";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime, shortId } from "@/lib/format";
import { useExamSession } from "@/features/exam-sessions/queries";
import {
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

const SESSION_TONE = {
  scheduled: "info",
  running: "warning",
  finished: "success",
  cancelled: "danger",
} as const;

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
    ? `/supervisor/exams/${examSessionId}`
    : "/supervisor/monitoring";

  const backButton = (
    <Button asChild variant="secondary" size="sm">
      <Link href={backHref}>
        <ArrowLeft className="mr-2 h-4 w-4" aria-hidden="true" />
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
              description="Open a student from an exam session, monitoring session, or event review to load participant details."
              action={
                <Button asChild variant="secondary" size="sm">
                  <Link href="/supervisor/monitoring">Open monitoring</Link>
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
        description="Participant record and monitoring context for the selected exam session."
      />

      <AlertMessage title="Session-scoped student view">
        This page only uses the participant record and monitoring data for the
        selected exam session. It does not load general account details or
        account settings.
      </AlertMessage>

      <div className="grid gap-5 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Student and participation</CardTitle>
            <CardDescription>
              Identifying information from the exam session participant list.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <DetailList>
              <DetailItem label="Student" wide>
                <span className="font-medium">{studentName}</span>
              </DetailItem>
              <DetailItem label="Student ID" mono>
                {participant.student_id}
              </DetailItem>
              <DetailItem label="Participant ID" mono>
                {participant.id}
              </DetailItem>
              <DetailItem label="Join status">
                <StatusBadge
                  tone={
                    PARTICIPANT_STATUS_BADGE_VARIANT[
                      participant.join_status
                    ] ?? "neutral"
                  }
                >
                  {participantStatusLabel(participant.join_status)}
                </StatusBadge>
              </DetailItem>
              <DetailItem label="Joined at">
                {formatDateTime(participant.joined_at)}
              </DetailItem>
              <DetailItem label="Submitted at">
                {formatDateTime(participant.submitted_at)}
              </DetailItem>
            </DetailList>
            <p className="mt-4 text-xs leading-5 text-secondary">
              Email and other account fields are not shown here. Account
              settings are managed by administrators.
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Exam session</CardTitle>
            <CardDescription>
              The supervised session where this participant is assigned.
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
              <>
                <DetailList>
                  <DetailItem label="Exam" wide>
                    <span className="font-medium">
                      {exam.isLoading
                        ? "Loading…"
                        : exam.data?.title ??
                          shortId(examSessionQuery.data.exam_id)}
                    </span>
                  </DetailItem>
                  <DetailItem label="Session status">
                    <StatusBadge
                      tone={
                        SESSION_TONE[examSessionQuery.data.status] ?? "neutral"
                      }
                    >
                      {examSessionStatusLabel(examSessionQuery.data.status)}
                    </StatusBadge>
                  </DetailItem>
                  <DetailItem label="Session ID" mono>
                    {examSessionQuery.data.id}
                  </DetailItem>
                  <DetailItem label="Scheduled start">
                    {formatDateTime(examSessionQuery.data.scheduled_start)}
                  </DetailItem>
                  <DetailItem label="Scheduled end">
                    {formatDateTime(examSessionQuery.data.scheduled_end)}
                  </DetailItem>
                  <DetailItem label="Started at">
                    {formatDateTime(examSessionQuery.data.started_at)}
                  </DetailItem>
                </DetailList>
                <div className="mt-4">
                  <Button asChild variant="secondary" size="sm">
                    <Link href={`/supervisor/exams/${examSessionId}`}>
                      <CalendarClock
                        className="mr-2 h-3.5 w-3.5"
                        aria-hidden="true"
                      />
                      Open exam session
                    </Link>
                  </Button>
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Monitoring sessions</CardTitle>
          <CardDescription>
            Monitoring records for this participant in the selected exam
            session. Lifecycle, calibration, and worker state are different
            signals.
          </CardDescription>
        </CardHeader>
        <CardContent className="px-0 pb-0 pt-0">
          {monitoringOptions.isLoading ? (
            <LoadingState label="Loading monitoring sessions…" />
          ) : monitoringOptions.isError ? (
            <ErrorState
              message={getApiErrorMessage(monitoringOptions.error)}
              onRetry={() => void monitoringOptions.refetch()}
            />
          ) : studentMonitoring.length === 0 ? (
            <EmptyState
              icon={MonitorCheck}
              title="No monitoring sessions"
              description="The backend returned no monitoring sessions for this student in this exam session."
            />
          ) : (
            <ul className="divide-y divide-border">
              {studentMonitoring.map((item) => (
                <li
                  key={item.id}
                  className="flex flex-col gap-3 px-5 py-4 transition-colors hover:bg-slate-50/70 lg:flex-row lg:items-center lg:justify-between"
                >
                  <div className="min-w-0 space-y-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="font-mono text-xs font-medium text-foreground">
                        {shortId(item.id)}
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
                      >
                        Calibration:{" "}
                        {calibrationStatusLabel(item.calibration_status)}
                      </StatusBadge>
                    </div>
                    <dl className="flex flex-wrap gap-x-5 gap-y-1.5 text-xs">
                      <div>
                        <dt className="inline text-secondary">
                          Worker availability:{" "}
                        </dt>
                        <dd className="inline font-medium text-foreground">
                          {item.worker_available ? "Available" : "Unavailable"}
                        </dd>
                      </div>
                      <div>
                        <dt className="inline text-secondary">Worker state: </dt>
                        <dd className="inline font-mono text-[11px] text-foreground">
                          {item.worker_state || "unknown"}
                        </dd>
                      </div>
                      <div>
                        <dt className="inline text-secondary">Recorded: </dt>
                        <dd className="inline text-foreground">
                          {formatDateTime(item.started_at)} –{" "}
                          {formatDateTime(item.ended_at)}
                        </dd>
                      </div>
                    </dl>
                  </div>
                  <div className="flex shrink-0 flex-wrap gap-2">
                    <Button asChild variant="secondary" size="sm">
                      <Link
                        href={`/supervisor/monitoring/${item.id}?exam_session_id=${examSessionId}`}
                      >
                        View monitoring
                      </Link>
                    </Button>
                    <Button asChild variant="secondary" size="sm">
                      <Link
                        href={`/supervisor/reviews?exam_session_id=${examSessionId}&monitoring_session_id=${item.id}`}
                      >
                        Review events
                      </Link>
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
