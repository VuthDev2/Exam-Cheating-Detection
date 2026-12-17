"use client";

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ArrowLeft, Play, Square } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { examSessionsApi, monitoringApi } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime, shortId } from "@/lib/format";
import type { ExamSessionStatus } from "@/types";
import {
  EXAM_SESSION_STATUS_BADGE_VARIANT,
  examSessionStatusLabel,
} from "@/features/exam-sessions/constants";
import { useExamSession } from "@/features/exam-sessions/queries";
import {
  studentExamSessionsQueryKeys,
} from "@/features/exam-sessions/queries";
import {
  studentMonitoringQueryKeys,
} from "@/features/monitoring/queries";
import type { Participant, MonitoringSession } from "@/types";

export function StudentSessionDetail({ sessionId }: { sessionId: string }) {
  const queryClient = useQueryClient();
  const query = useExamSession(sessionId);
  const [participant, setParticipant] = useState<Participant | null>(null);
  const [monitoring, setMonitoring] = useState<MonitoringSession | null>(null);
  const [monitoringError, setMonitoringError] = useState<string | null>(null);
  const [confirmStop, setConfirmStop] = useState(false);

  const joinMutation = useMutation({
    mutationFn: () => examSessionsApi.join(sessionId),
    onSuccess: (data) => {
      setParticipant(data);
      toast.success("Joined exam session.");
      void queryClient.invalidateQueries({
        queryKey: studentExamSessionsQueryKeys.all,
      });
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error));
    },
  });

  const submitMutation = useMutation({
    mutationFn: () => examSessionsApi.submit(sessionId),
    onSuccess: (data) => {
      setParticipant(data);
      toast.success("Exam session submitted.");
      void queryClient.invalidateQueries({
        queryKey: studentExamSessionsQueryKeys.all,
      });
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error));
    },
  });

  const startMonitoringMutation = useMutation({
    mutationFn: () => monitoringApi.start(sessionId),
    onSuccess: (data) => {
      setMonitoring(data.monitoring_session);
      setMonitoringError(null);
      toast.success("Monitoring session ready.");
      void queryClient.invalidateQueries({
        queryKey: studentMonitoringQueryKeys.all,
      });
    },
    onError: (error) => {
      const message = getApiErrorMessage(error);
      setMonitoringError(message);
      toast.error(message);
    },
  });

  const stopMonitoringMutation = useMutation({
    mutationFn: () => monitoringApi.stop(monitoring!.id),
    onSuccess: (data) => {
      setMonitoring(data.monitoring_session);
      toast.success("Monitoring stopped.");
      setConfirmStop(false);
      void queryClient.invalidateQueries({
        queryKey: studentMonitoringQueryKeys.all,
      });
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error));
      setConfirmStop(false);
    },
  });

  const backButton = (
    <Button asChild variant="secondary" size="sm">
      <Link href="/student/exams">
        <ArrowLeft className="mr-2 h-4 w-4" />
        Back to my exams
      </Link>
    </Button>
  );

  if (query.isLoading) {
    return (
      <div className="space-y-4">
        {backButton}
        <LoadingState label="Loading exam session…" />
      </div>
    );
  }

  if (query.isError || !query.data) {
    return (
      <div className="space-y-4">
        {backButton}
        <ErrorState
          message={
            query.isError
              ? getApiErrorMessage(query.error)
              : "Exam session not found."
          }
          onRetry={() => void query.refetch()}
        />
      </div>
    );
  }

  const session = query.data;
  const terminal =
    session.status === "finished" || session.status === "cancelled";
  const busy =
    joinMutation.isPending ||
    submitMutation.isPending ||
    startMonitoringMutation.isPending ||
    stopMonitoringMutation.isPending;

  const canJoin =
    !terminal && (participant?.join_status ?? "invited") === "invited";
  const canSubmit =
    !terminal &&
    (participant?.join_status === "joined" ||
      participant?.join_status === "submitted");

  return (
    <div className="space-y-6">
      <div>{backButton}</div>

      <PageHeader
        title={`Exam session ${shortId(session.id)}`}
        description="Session schedule, participation, and monitoring."
      />

      <Card>
        <CardHeader>
          <CardTitle>Session details</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid gap-x-8 gap-y-5 sm:grid-cols-2">
            <div>
              <dt className="text-sm text-secondary">Status</dt>
              <dd className="mt-1">
                <Badge
                  variant={
                    EXAM_SESSION_STATUS_BADGE_VARIANT[session.status as ExamSessionStatus] ??
                    "default"
                  }
                >
                  {examSessionStatusLabel(session.status)}
                </Badge>
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Exam ID</dt>
              <dd className="mt-1 break-all font-mono text-xs text-foreground">
                {session.exam_id}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Scheduled start</dt>
              <dd className="mt-1 text-sm text-foreground">
                {formatDateTime(session.scheduled_start)}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Scheduled end</dt>
              <dd className="mt-1 text-sm text-foreground">
                {formatDateTime(session.scheduled_end)}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Started at</dt>
              <dd className="mt-1 text-sm text-foreground">
                {formatDateTime(session.started_at)}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Ended at</dt>
              <dd className="mt-1 text-sm text-foreground">
                {formatDateTime(session.ended_at)}
              </dd>
            </div>
          </dl>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Participation</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {participant && (
            <p className="text-sm text-secondary">
              Join status: <strong>{participant.join_status}</strong>
              {participant.submitted_at
                ? ` · Submitted ${formatDateTime(participant.submitted_at)}`
                : ""}
            </p>
          )}
          {!participant && (
            <p className="text-sm text-secondary">
              Join status is not loaded until you join or submit.
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            {canJoin && (
              <Button
                onClick={() => joinMutation.mutate()}
                disabled={busy}
              >
                Join exam session
              </Button>
            )}
            {canSubmit && (
              <Button
                variant="secondary"
                onClick={() => submitMutation.mutate()}
                disabled={busy || participant?.join_status === "submitted"}
              >
                {participant?.join_status === "submitted"
                  ? "Submitted"
                  : "Submit exam session"}
              </Button>
            )}
            {terminal && (
              <p className="text-sm text-secondary">
                This session is {session.status}; no further actions.
              </p>
            )}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Monitoring</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <p className="text-sm text-secondary">
            Monitoring is available only after you join. Camera and
            video are not shown here; only persisted session status.
          </p>
          {monitoringError && (
            <div
              role="alert"
              className="rounded-md border border-danger/20 bg-danger/5 px-3 py-2 text-sm text-danger"
            >
              {monitoringError}
            </div>
          )}
          {monitoring && (
            <dl className="grid gap-x-8 gap-y-3 sm:grid-cols-2">
              <div>
                <dt className="text-sm text-secondary">Monitoring status</dt>
                <dd className="mt-1 text-sm text-foreground">
                  {monitoring.status}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Calibration</dt>
                <dd className="mt-1 text-sm text-foreground">
                  {monitoring.calibration_status}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Worker</dt>
                <dd className="mt-1 text-sm text-foreground">
                  {monitoring.worker_state}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Started at</dt>
                <dd className="mt-1 text-sm text-foreground">
                  {formatDateTime(monitoring.started_at)}
                </dd>
              </div>
            </dl>
          )}
          <div className="flex flex-wrap gap-2">
            <Button
              onClick={() => startMonitoringMutation.mutate()}
              disabled={busy}
            >
              <Play className="mr-2 h-4 w-4" />
              {monitoring ? "Refresh monitoring" : "Start monitoring"}
            </Button>
            {monitoring &&
              monitoring.status !== "ended" &&
              monitoring.status !== "failed" && (
                <Button
                  variant="secondary"
                  onClick={() => setConfirmStop(true)}
                  disabled={busy}
                >
                  <Square className="mr-2 h-4 w-4" />
                  Stop monitoring
                </Button>
              )}
          </div>
        </CardContent>
      </Card>

      <ConfirmDialog
        open={confirmStop}
        onOpenChange={(open) => {
          if (!open) setConfirmStop(false);
        }}
        title="Stop monitoring"
        description="Stop the monitoring session for this exam?"
        confirmLabel="Stop"
        destructive
        loading={stopMonitoringMutation.isPending}
        onConfirm={() => stopMonitoringMutation.mutate()}
      />
    </div>
  );
}

export { StudentSessionDetail as StudentExamDetail };
export { StudentSessionDetail as StudentExamSessionDetail };
