"use client";

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  ArrowLeft,
  Download,
  FileText,
  RefreshCw,
  Square,
  Video,
} from "lucide-react";
import { StatusBadge } from "@/components/ui/status-badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { DetailItem, DetailList } from "@/components/ui/detail-list";
import { PageHeader } from "@/components/ui/page-header";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { EmptyState } from "@/components/feedback/empty-state";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { AlertMessage } from "@/components/feedback/alert-message";
import { monitoringApi, saveDownloadedBlob } from "@/lib/api";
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
import { useMonitoringSocket } from "@/hooks/use-monitoring-socket";
import { LiveCameraFeed } from "@/features/monitoring/live-camera-feed";
import { SessionChatPanel } from "@/features/monitoring/session-chat-panel";
import {
  computeSessionRisk,
  groupMonitoringIncidents,
} from "@/features/monitoring/incidents";

export function MonitoringDetail({
  monitoringSessionId,
  examSessionId,
  context = "admin",
}: {
  monitoringSessionId: string;
  examSessionId?: string;
  context?: "admin" | "supervisor";
}) {
  const queryClient = useQueryClient();
  const query = useMonitoringSession(monitoringSessionId);
  const examSessionQuery = useExamSession(examSessionId);
  const participantMap = useParticipantMap(examSessionId);
  const [confirmStop, setConfirmStop] = useState(false);
  const [actionResult, setActionResult] = useState<string | null>(null);
  const [downloadBusy, setDownloadBusy] = useState<
    "html" | "pdf" | "recording" | null
  >(null);
  const [eventView, setEventView] = useState<"grouped" | "raw">("grouped");

  const session = query.data;
  const participant = session
    ? participantMap.participantsById.get(session.participant_id)
    : undefined;
  const student = useStudentDetail(participant?.student_id);
  const exam = useExam(examSessionQuery.data?.exam_id);
  const recentEvents = useRecentMonitoringEvents(session?.id);

  useMonitoringSocket(
    monitoringSessionId ? [`monitoring:${monitoringSessionId}`] : [],
    (message) => {
      if (
        message.type === "frame_observed" ||
        message.type === "monitoring_stopped" ||
        message.type === "monitoring_started"
      ) {
        void queryClient.invalidateQueries({
          queryKey: monitoringQueryKeys.all,
        });
      }
    }
  );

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

  const handleDownloadReport = async (format: "html" | "pdf") => {
    setDownloadBusy(format);
    try {
      const blob = await monitoringApi.downloadReport(
        monitoringSessionId,
        format
      );
      saveDownloadedBlob(
        blob,
        `monitoring-report-${monitoringSessionId}.${format}`
      );
    } catch (error) {
      toast.error(getApiErrorMessage(error));
    } finally {
      setDownloadBusy(null);
    }
  };

  const handleDownloadRecording = async () => {
    setDownloadBusy("recording");
    try {
      const blob = await monitoringApi.downloadScreenRecording(
        monitoringSessionId
      );
      saveDownloadedBlob(
        blob,
        `screen-recording-${monitoringSessionId}.webm`
      );
    } catch (error) {
      toast.error(getApiErrorMessage(error));
    } finally {
      setDownloadBusy(null);
    }
  };

  const basePath = context === "supervisor" ? "/supervisor" : "/admin";
  const backHref = examSessionId
    ? `${basePath}/monitoring?exam_session_id=${examSessionId}`
    : `${basePath}/monitoring`;

  const backButton = (
    <Button asChild variant="ghost" size="sm" className="-ml-2">
      <Link href={backHref}>
        <ArrowLeft className="mr-1.5 h-4 w-4" aria-hidden="true" />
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
  const reviewBase = context === "supervisor" ? "/supervisor/reviews" : "/admin/events";
  const eventReviewHref = examSessionId
    ? `${reviewBase}?exam_session_id=${examSessionId}&monitoring_session_id=${session.id}`
    : `${reviewBase}?monitoring_session_id=${session.id}`;

  const examTitle = exam.data?.title;

  return (
    <div className="space-y-6">
      <PageHeader
        back={backButton}
        title="Monitoring session"
        description={`Saved monitoring state for ${shortId(session.id)}.`}
        actions={
          <div className="flex flex-wrap gap-2">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => void handleDownloadReport("html")}
              disabled={downloadBusy !== null}
            >
              <FileText className="mr-2 h-4 w-4" aria-hidden="true" />
              {downloadBusy === "html" ? "Preparing…" : "HTML report"}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => void handleDownloadReport("pdf")}
              disabled={downloadBusy !== null}
            >
              <Download className="mr-2 h-4 w-4" aria-hidden="true" />
              {downloadBusy === "pdf" ? "Preparing…" : "PDF report"}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => void handleDownloadRecording()}
              disabled={downloadBusy !== null}
            >
              <Video className="mr-2 h-4 w-4" aria-hidden="true" />
              {downloadBusy === "recording"
                ? "Preparing…"
                : "Screen recording"}
            </Button>
            <Button variant="secondary" size="sm" onClick={invalidate}>
              <RefreshCw className="mr-2 h-4 w-4" aria-hidden="true" />
              Refresh
            </Button>
          </div>
        }
      />

      {actionResult && (
        <AlertMessage tone="info" role="status">
          {actionResult}
        </AlertMessage>
      )}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:items-start">
        <Card>
          <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <CardTitle>Live student camera</CardTitle>
              <CardDescription>
                Real-time camera feed from the student&apos;s browser while
                monitoring is active.
              </CardDescription>
            </div>
            <div className="flex items-center gap-2">
              <StatusBadge tone={monitoringStatusBadgeVariant(session.status)}>
                {monitoringStatusLabel(session.status)}
              </StatusBadge>
              <StatusBadge
                tone={calibrationStatusBadgeVariant(session.calibration_status)}
              >
                {calibrationStatusLabel(session.calibration_status)}
              </StatusBadge>
            </div>
          </CardHeader>
          <CardContent>
            <LiveCameraFeed
              monitoringSessionId={monitoringSessionId}
              isActive={
                session.status === "connecting" ||
                session.status === "calibrating" ||
                session.status === "monitoring"
              }
            />
          </CardContent>
        </Card>

        <SessionChatPanel
          channel={`monitoring:${monitoringSessionId}`}
          title="Student chat"
          subtitle="Send a private real-time message to this student during the session."
        />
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
                this page from the monitoring list to load it.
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
              <DetailList>
                <DetailItem label="Student">
                  <span className="font-medium">
                    {student.isLoading
                      ? "Loading…"
                      : student.data
                        ? student.data.full_name
                        : "Student record unavailable"}
                  </span>
                  {student.data && (
                    <span className="mt-0.5 block text-secondary">
                      {student.data.email}
                    </span>
                  )}
                  <Link
                    href={
                      context === "supervisor"
                        ? `/supervisor/users/${participant.student_id}?exam_session_id=${participant.exam_session_id}`
                        : `/admin/users/${participant.student_id}`
                    }
                    className="mt-1 inline-block text-xs text-primary underline-offset-4 hover:underline"
                  >
                    View student account
                  </Link>
                </DetailItem>
                <DetailItem label="Participant join status">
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
                <DetailItem label="Exam session">
                  {examSessionQuery.isLoading ? (
                    "Loading…"
                  ) : examSessionQuery.isError ? (
                    "Exam session details unavailable"
                  ) : (
                    <Link
                      href={
                        context === "supervisor"
                          ? `/supervisor/exams/${participant.exam_session_id}`
                          : `/admin/exam-sessions/${participant.exam_session_id}`
                      }
                      className="text-primary underline-offset-4 hover:underline"
                    >
                      {examTitle ?? shortId(participant.exam_session_id)} ·{" "}
                      {shortId(participant.exam_session_id)}
                    </Link>
                  )}
                </DetailItem>
                <DetailItem label="Exam session ID" mono>
                  {participant.exam_session_id}
                </DetailItem>
                <DetailItem label="Participant ID" mono>
                  {participant.id}
                </DetailItem>
              </DetailList>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <CardTitle>Recent saved events</CardTitle>
                {recentEvents.data && recentEvents.data.length > 0 && (() => {
                  const risk = computeSessionRisk(recentEvents.data);
                  return (
                    <StatusBadge tone={risk.tone}>
                      {risk.label} ({risk.score}/100)
                    </StatusBadge>
                  );
                })()}
              </div>
              <CardDescription>
                Consecutive same-type observations within 60s are grouped into incidents.
              </CardDescription>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {recentEvents.data && recentEvents.data.length > 0 && (
                <div className="flex items-center gap-1 rounded-lg border border-border bg-background p-0.5">
                  <button
                    type="button"
                    onClick={() => setEventView("grouped")}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                      eventView === "grouped"
                        ? "bg-surface text-foreground shadow-subtle"
                        : "text-secondary hover:text-foreground"
                    }`}
                  >
                    Incidents
                  </button>
                  <button
                    type="button"
                    onClick={() => setEventView("raw")}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                      eventView === "raw"
                        ? "bg-surface text-foreground shadow-subtle"
                        : "text-secondary hover:text-foreground"
                    }`}
                  >
                    Raw ({recentEvents.data.length})
                  </button>
                </div>
              )}
              <Button asChild variant="secondary" size="sm">
                <Link href={eventReviewHref}>Open event review</Link>
              </Button>
            </div>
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
                description="No saved events were returned for this monitoring session."
              />
            ) : eventView === "grouped" ? (
              <div className="divide-y divide-border">
                {groupMonitoringIncidents(recentEvents.data).map((incident) => (
                  <div
                    key={incident.id}
                    className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-start sm:justify-between"
                  >
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="inline-flex rounded-md border border-border bg-background px-2 py-0.5 text-xs font-medium text-foreground">
                          {eventTypeLabel(incident.event_type)}
                        </span>
                        {incident.count > 1 && (
                          <StatusBadge tone="warning" dot={false}>
                            {incident.count}× in {incident.duration_seconds}s
                          </StatusBadge>
                        )}
                        <span className="text-xs text-secondary">
                          {formatDateTime(incident.start_at)}
                        </span>
                      </div>
                      <p className="text-sm text-foreground">
                        {incident.sample_event.description}
                      </p>
                    </div>
                    <div className="flex shrink-0 gap-4 text-xs text-secondary">
                      <span>
                        Confidence:{" "}
                        {incident.max_confidence === null
                          ? "Not provided"
                          : incident.max_confidence}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="divide-y divide-border">
                {recentEvents.data.map((event) => (
                  <div
                    key={event.id}
                    className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-start sm:justify-between"
                  >
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="inline-flex rounded-md border border-border bg-background px-2 py-0.5 text-xs font-medium text-secondary">
                          {eventTypeLabel(event.event_type)}
                        </span>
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
      </div>

      <div className="grid gap-4 xl:grid-cols-3">
        <Card>
          <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <CardTitle>Lifecycle state</CardTitle>
              <CardDescription>Saved monitoring session state.</CardDescription>
            </div>
            {session.status !== "ended" && (
              <Button
                variant="destructive"
                size="sm"
                onClick={() => setConfirmStop(true)}
                disabled={stopMutation.isPending}
              >
                <Square className="mr-2 h-3.5 w-3.5" aria-hidden="true" />
                Stop session
              </Button>
            )}
          </CardHeader>
          <CardContent>
            <DetailList>
              <DetailItem label="Started at">
                {session.started_at
                  ? formatDateTime(session.started_at)
                  : "Not started"}
              </DetailItem>
              <DetailItem label="Ended at">
                {session.ended_at
                  ? formatDateTime(session.ended_at)
                  : "Not ended"}
              </DetailItem>
              <DetailItem label="Created">
                {formatDateTime(session.created_at)}
              </DetailItem>
              <DetailItem label="Last updated">
                {formatDateTime(session.updated_at)}
              </DetailItem>
              <DetailItem label="Monitoring session ID" mono wide>
                {session.id}
              </DetailItem>
              <DetailItem label="Participant ID" mono wide>
                {session.participant_id}
              </DetailItem>
            </DetailList>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Worker state</CardTitle>
            <CardDescription>
              Worker availability from the server process.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <DetailList>
              <DetailItem label="Worker availability">
                <StatusBadge tone={workerRunning ? "success" : "neutral"}>
                  {workerRunning ? "Running" : "Unavailable"}
                </StatusBadge>
              </DetailItem>
              <DetailItem label="Worker state" mono>
                {session.worker_state || "unavailable"}
              </DetailItem>
              <DetailItem label="Worker available flag">
                {session.worker_available ? "true" : "false"}
              </DetailItem>
              <DetailItem label="Worker instance ID">
                <span className="text-secondary">
                  Not exposed by the backend API.
                </span>
              </DetailItem>
            </DetailList>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Camera and video</CardTitle>
            <CardDescription>
              Transport diagnostics.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <DetailList>
              <DetailItem label="Camera availability">
                Not reported by the backend
              </DetailItem>
              <DetailItem label="Frame reception">
                Not reported by the backend
              </DetailItem>
              <DetailItem label="Video transport">Not connected</DetailItem>
              <DetailItem label="Real-time updates">
                Available (WebSocket)
              </DetailItem>
            </DetailList>
          </CardContent>
        </Card>
      </div>

      <ConfirmDialog
        open={confirmStop}
        onOpenChange={setConfirmStop}
        title="Stop monitoring session"
        description="Stop the monitoring worker for this session? The lifecycle state will change to disconnected or failed."
        confirmLabel="Stop session"
        destructive
        loading={stopMutation.isPending}
        onConfirm={handleStop}
      />
    </div>
  );
}
