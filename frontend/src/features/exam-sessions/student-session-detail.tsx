"use client";

import { useEffect, useRef, useState } from "react";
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
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [lastObservations, setLastObservations] = useState<Record<string, unknown> | null>(null);
  const [capturing, setCapturing] = useState(false);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null);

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

  const stopCamera = () => {
    if (intervalRef.current) {
      clearInterval(intervalRef.current);
      intervalRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    if (videoRef.current) videoRef.current.srcObject = null;
    setCapturing(false);
  };

  const captureFrame = async () => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (!video || !canvas || !monitoring) return;
    if (video.readyState < 2) return;
    const width = video.videoWidth || 640;
    const height = video.videoHeight || 480;
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.drawImage(video, 0, 0, width, height);
    const blob = await new Promise<Blob | null>((resolve) =>
      canvas.toBlob(resolve, "image/jpeg", 0.7)
    );
    if (!blob) return;
    try {
      const result = await monitoringApi.submitFrame(monitoring.id, blob);
      setLastObservations(result);
    } catch (error) {
      setCameraError(getApiErrorMessage(error));
    }
  };

  const startCamera = async () => {
    setCameraError(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraError("Camera access is not supported in this browser.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { width: 640, height: 480 },
      });
      streamRef.current = stream;
      if (videoRef.current) videoRef.current.srcObject = stream;
      setCapturing(true);
      if (intervalRef.current) clearInterval(intervalRef.current);
      intervalRef.current = setInterval(() => {
        void captureFrame();
      }, 2000);
    } catch (error) {
      setCameraError(
        error instanceof Error ? error.message : "Camera access denied."
      );
    }
  };

  useEffect(() => {
    const active =
      monitoring?.worker_available === true &&
      monitoring?.worker_state === "running";
    if (active && !streamRef.current) {
      void startCamera();
    }
    if (!active && streamRef.current) {
      stopCamera();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [monitoring?.worker_available, monitoring?.worker_state]);

  useEffect(() => {
    return () => {
      stopCamera();
    };
  }, []);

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
        description="Session schedule, participation, and camera detection."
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
          <CardTitle>Camera & detection</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <p className="text-sm text-secondary">
            Start monitoring turns on your camera and begins cheating
            detection. Your camera preview is shown below while
            monitoring is active.
          </p>

          <div className="overflow-hidden rounded-lg border border-border bg-black/5">
            <video
              ref={videoRef}
              autoPlay
              playsInline
              muted
              className="aspect-video w-full bg-black"
            />
            <canvas ref={canvasRef} className="hidden" />
          </div>

          {cameraError && (
            <div
              role="alert"
              className="rounded-md border border-danger/20 bg-danger/5 px-3 py-2 text-sm text-danger"
            >
              {cameraError}
            </div>
          )}

          {capturing && (
            <p className="text-xs text-secondary">
              Capturing a frame every 2 seconds for detection.
            </p>
          )}

          {lastObservations && (
            <div className="rounded-md border border-border bg-surface px-3 py-2 text-xs text-secondary">
              <p className="font-medium text-foreground">Last frame</p>
              <p className="mt-1">
                Faces: {String(lastObservations.face_count ?? "unknown")}
                {Array.isArray(lastObservations.recorded_events) &&
                (lastObservations.recorded_events as string[]).length > 0
                  ? ` · Events: ${(lastObservations.recorded_events as string[]).join(", ")}`
                  : " · No events"}
              </p>
              {lastObservations.calibration &&
          typeof lastObservations.calibration === "object" ? (
            <p className="mt-1">
              Calibration:{" "}
              {String(
                (lastObservations.calibration as Record<string, unknown>)
                  .samples ?? 0
              )}
              /{String(
                (lastObservations.calibration as Record<string, unknown>)
                  .required ?? 0
              )}
            </p>
          ) : null}
            </div>
          )}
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
