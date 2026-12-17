"use client";

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ArrowLeft, RefreshCw, Square } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { EmptyState } from "@/components/feedback/empty-state";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { monitoringApi } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime, shortId } from "@/lib/format";
import {
  PARTICIPANT_STATUS_BADGE_VARIANT,
  participantStatusLabel,
} from "@/features/participants/constants";
import { useStudentDetail } from "@/features/participants/queries";
import { useExamSession } from "@/features/exam-sessions/queries";
import { useExam } from "@/features/exams/queries";
import { useParticipantMap } from "@/features/monitoring/use-participant-map";
import {
  calibrationStatusBadgeVariant,
  calibrationStatusLabel,
  eventTypeLabel,
  monitoringStatusBadgeVariant,
  monitoringStatusLabel,
  stopResultMessage,
} from "@/features/monitoring/constants";
import {
  monitoringQueryKeys,
  useMonitoringSession,
  useRecentMonitoringEvents,
} from "@/features/monitoring/queries";

export function SupervisorMonitoringDetail({
  monitoringSessionId,
  examSessionId,
}: {
  monitoringSessionId: string;
  examSessionId?: string;
}) {
  const queryClient = useQueryClient();
  const query = useMonitoringSession(monitoringSessionId);
  const examSessionQuery = useExamSession(examSessionId);
  const participantMap = useParticipantMap(examSessionId);
  const [confirmStop, setConfirmStop] = useState(false);
  const [actionResult, setActionResult] = useState<string | null>(null);

  const session = query.data;
  const participant = session
    ? participantMap.participantsById.get(session.participant_id)
    : undefined;
  const student = useStudentDetail(participant?.student_id);
  const exam = useExam(examSessionQuery.data?.exam_id);
  const recentEvents = useRecentMonitoringEvents(session?.id);

  const stopMutation = useMutation({
    mutationFn: () => monitoringApi.stop(monitoringSessionId),
  });

  const invalidate = () => {
    void queryClient.invalidateQueries({
      queryKey: monitoringQueryKeys.all,
    });
  };

  const handleStop = async () => {
    setActionResult(null);
    try {
      const result = await stopMutation.mutateAsync();
      const message = stopResultMessage(result.result);
      setActionResult(message);
      toast.success(message);
      setConfirmStop(false);
      invalidate();
    } catch (error) {
      const message = getApiErrorMessage(error);
      setActionResult(message);
      toast.error(message);
      setConfirmStop(false);
    }
  };

  const backHref = examSessionId
    ? `/supervisor/monitoring?exam_session_id=${examSessionId}`
    : "/supervisor/monitoring";

  const backButton = (
    <Button asChild variant="secondary" size="sm">
      <Link href={backHref}>
        <ArrowLeft className="mr-2 h-4 w-4" />
        Back to monitoring
      </Link>
    </Button>
  );

  if (query.isLoading) {
    return (
      <div className="space-y-4">
        {backButton}
        <LoadingState label="Loading monitoring session…" />
      </div>
    );
  }

  if (query.isError || !session) {
    return (
      <div className="space-y-4">
        {backButton}
        <ErrorState
          message={
            query.isError
              ? getApiErrorMessage(query.error)
              : "Monitoring session not found."
          }
          onRetry={() => void query.refetch()}
        />
      </div>
    );
  }

  const workerRunning =
    session.worker_available && session.worker_state === "running";
  const eventReviewHref = examSessionId
    ? `/supervisor/reviews?exam_session_id=${examSessionId}&monitoring_session_id=${session.id}`
    : `/supervisor/reviews?monitoring_session_id=${session.id}`;

  const examTitle = exam.data?.title;

  return (
    <div className="space-y-6">
      <div>{backButton}</div>

      <PageHeader
        title="Monitoring session"
        description={`Persisted lifecycle and worker state for ${shortId(session.id)}.`}
        actions={
          <>
            <Button variant="secondary" size="sm" onClick={invalidate}>
              <RefreshCw className="mr-2 h-3.5 w-3.5" />
              Refresh
            </Button>
            {session.status !== "ended" && (
              <Button
                variant="danger"
                size="sm"
                onClick={() => setConfirmStop(true)}
                disabled={stopMutation.isPending}
              >
                <Square className="mr-2 h-3.5 w-3.5" />
                Stop session
              </Button>
            )}
          </>
        }
      />

      {actionResult && (
        <div
          role="status"
          className="rounded-md border border-border bg-surface px-3 py-2 text-sm text-foreground"
        >
          {actionResult}
        </div>
      )}

      <div
        role="note"
        className="rounded-md border border-border bg-surface px-4 py-3 text-sm text-secondary"
      >
        <p className="font-medium text-foreground">
          Live video is not connected.
        </p>
        <p className="mt-1">
          The backend does not provide a camera stream, frame feed, or WebSocket.
          This page shows persisted monitoring state, in-memory worker registry
          state, and saved event records. It is not a real-time view.
        </p>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Lifecycle state</CardTitle>
            <CardDescription>
              Persisted monitoring session state from the database.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <dl className="grid gap-x-6 gap-y-4 sm:grid-cols-2">
              <div>
                <dt className="text-sm text-secondary">Monitoring status</dt>
                <dd className="mt-1">
                  <Badge
                    variant={monitoringStatusBadgeVariant(session.status)}
                  >
                    {monitoringStatusLabel(session.status)}
                  </Badge>
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Calibration status</dt>
                <dd className="mt-1">
                  <Badge
                    variant={calibrationStatusBadgeVariant(
                      session.calibration_status
                    )}
                  >
                    {calibrationStatusLabel(session.calibration_status)}
                  </Badge>
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Started at</dt>
                <dd className="mt-1 text-sm text-foreground">
                  {session.started_at
                    ? formatDateTime(session.started_at)
                    : "Not started"}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Ended at</dt>
                <dd className="mt-1 text-sm text-foreground">
                  {session.ended_at
                    ? formatDateTime(session.ended_at)
                    : "Not ended"}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Created</dt>
                <dd className="mt-1 text-sm text-foreground">
                  {formatDateTime(session.created_at)}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Last updated</dt>
                <dd className="mt-1 text-sm text-foreground">
                  {formatDateTime(session.updated_at)}
                </dd>
              </div>
              <div className="sm:col-span-2">
                <dt className="text-sm text-secondary">Monitoring session ID</dt>
                <dd className="mt-1 break-all font-mono text-xs text-foreground">
                  {session.id}
                </dd>
              </div>
              <div className="sm:col-span-2">
                <dt className="text-sm text-secondary">Participant ID</dt>
                <dd className="mt-1 break-all font-mono text-xs text-foreground">
                  {session.participant_id}
                </dd>
              </div>
            </dl>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Worker registry state</CardTitle>
            <CardDescription>
              In-memory state for the backend server process. This is not
              stored in the database.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <dl className="grid gap-x-6 gap-y-4 sm:grid-cols-2">
              <div>
                <dt className="text-sm text-secondary">Worker availability</dt>
                <dd className="mt-1">
                  <Badge variant={workerRunning ? "success" : "default"}>
                    {workerRunning ? "Running" : "Unavailable"}
                  </Badge>
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Registry state</dt>
                <dd className="mt-1 font-mono text-xs text-foreground">
                  {session.worker_state || "unavailable"}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">
                  Worker available flag
                </dt>
                <dd className="mt-1 text-sm text-foreground">
                  {session.worker_available ? "true" : "false"}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Worker instance ID</dt>
                <dd className="mt-1 text-sm text-secondary">
                  Not exposed by the backend API.
                </dd>
              </div>
            </dl>
            <p className="text-xs text-secondary">
              A running worker does not confirm camera readiness, calibration
              completion, frame reception, or an active video connection.
            </p>
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Participant and exam session</CardTitle>
            <CardDescription>
              Related records resolved from the exam session in the URL.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {!examSessionId ? (
              <p className="text-sm text-secondary">
                Participant and exam session context was not provided. Open
                this page from the monitoring list to load that information.
              </p>
            ) : participantMap.participantsQuery.isLoading ? (
              <p className="text-sm text-secondary">Loading participant…</p>
            ) : participantMap.participantsQuery.isError ? (
              <p role="alert" className="text-sm text-danger">
                {getApiErrorMessage(participantMap.participantsQuery.error)}
              </p>
            ) : !participant ? (
              <p className="text-sm text-secondary">
                No participant record in this exam session matches the
                monitoring session participant ID.
              </p>
            ) : (
              <dl className="grid gap-x-6 gap-y-4 sm:grid-cols-2">
                <div>
                  <dt className="text-sm text-secondary">Student</dt>
                  <dd className="mt-1 text-sm font-medium text-foreground">
                    {student.isLoading
                      ? "Loading…"
                      : student.data
                        ? student.data.full_name
                        : "Student record unavailable"}
                  </dd>
                  {student.data && (
                    <dd className="text-sm text-secondary">
                      {student.data.email}
                    </dd>
                  )}
                  <dd className="mt-1">
                    <Link
                      href={`/supervisor/users/${participant.student_id}`}
                      className="text-xs text-primary underline-offset-4 hover:underline"
                    >
                      View student account
                    </Link>
                  </dd>
                </div>
                <div>
                  <dt className="text-sm text-secondary">
                    Participant join status
                  </dt>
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
                  <dt className="text-sm text-secondary">Exam session</dt>
                  <dd className="mt-1 text-sm text-foreground">
                    {examSessionQuery.isLoading ? (
                      "Loading…"
                    ) : examSessionQuery.isError ? (
                      "Exam session details unavailable"
                    ) : (
                      <Link
                        href={`/supervisor/exams/${participant.exam_session_id}`}
                        className="text-primary underline-offset-4 hover:underline"
                      >
                        {examTitle ?? shortId(participant.exam_session_id)} ·{" "}
                        {shortId(participant.exam_session_id)}
                      </Link>
                    )}
                  </dd>
                </div>
                <div>
                  <dt className="text-sm text-secondary">Exam session ID</dt>
                  <dd className="mt-1 break-all font-mono text-xs text-foreground">
                    {participant.exam_session_id}
                  </dd>
                </div>
                <div>
                  <dt className="text-sm text-secondary">Participant ID</dt>
                  <dd className="mt-1 break-all font-mono text-xs text-foreground">
                    {participant.id}
                  </dd>
                </div>
              </dl>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Camera, frame, and video state</CardTitle>
            <CardDescription>
              Capabilities the current backend does not expose.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <dl className="grid gap-x-6 gap-y-4 sm:grid-cols-2">
              <div>
                <dt className="text-sm text-secondary">Camera availability</dt>
                <dd className="mt-1 text-sm text-foreground">
                  Not reported by the backend
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Frame reception</dt>
                <dd className="mt-1 text-sm text-foreground">
                  Not reported by the backend
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Video transport</dt>
                <dd className="mt-1 text-sm text-foreground">Not connected</dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Real-time updates</dt>
                <dd className="mt-1 text-sm text-foreground">
                  Not available (no WebSocket)
                </dd>
              </div>
            </dl>
            <p className="mt-4 text-xs text-secondary">
              Unknown values are shown as not reported. They are not zero
              values.
            </p>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <CardTitle>Recent persisted events</CardTitle>
            <CardDescription>
              The newest saved automated observations for this monitoring
              session, newest first.
            </CardDescription>
          </div>
          <Button asChild variant="secondary" size="sm">
            <Link href={eventReviewHref}>Open event review</Link>
          </Button>
        </CardHeader>
        <CardContent>
          {recentEvents.isLoading ? (
            <LoadingState label="Loading recent events…" />
          ) : recentEvents.isError ? (
            <ErrorState
              message={getApiErrorMessage(recentEvents.error)}
              onRetry={() => void recentEvents.refetch()}
            />
          ) : !recentEvents.data || recentEvents.data.length === 0 ? (
            <EmptyState
              title="No persisted events"
              description="The backend returned zero saved events for this monitoring session."
            />
          ) : (
            <div className="divide-y divide-border">
              {recentEvents.data.map((event) => (
                <div
                  key={event.id}
                  className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-start sm:justify-between"
                >
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="default">
                        {eventTypeLabel(event.event_type)}
                      </Badge>
                      <span className="text-xs text-secondary">
                        {formatDateTime(event.occurred_at)}
                      </span>
                    </div>
                    <p className="text-sm text-foreground">
                      {event.description}
                    </p>
                  </div>
                  <div className="flex shrink-0 gap-4 text-xs text-secondary">
                    <span>
                      Confidence:{" "}
                      {event.confidence === null
                        ? "Not provided"
                        : event.confidence}
                    </span>
                    <span>
                      Face count:{" "}
                      {event.face_count === null
                        ? "Not available"
                        : event.face_count}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      <ConfirmDialog
        open={confirmStop}
        onOpenChange={setConfirmStop}
        title="Stop monitoring session"
        description="Stop the monitoring worker for this session? The lifecycle state will be updated to disconnected or failed. This affects the active monitoring session."
        confirmLabel="Stop session"
        destructive
        loading={stopMutation.isPending}
        onConfirm={handleStop}
      />
    </div>
  );
}

export { SupervisorMonitoringDetail as SupervisorMonitoring };
export { SupervisorMonitoringDetail as MonitoringDetail };
