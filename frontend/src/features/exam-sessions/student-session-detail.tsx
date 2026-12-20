"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  ArrowLeft,
  CalendarClock,
  Camera,
  CheckCircle2,
  Play,
  Square,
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
import { PageHeader } from "@/components/ui/page-header";
import { AlertMessage } from "@/components/feedback/alert-message";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { examSessionsApi, monitoringApi } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime, shortId } from "@/lib/format";
import type { ExamSessionStatus } from "@/types";
import { examSessionStatusLabel } from "@/features/exam-sessions/constants";
import {
  studentExamSessionsQueryKeys,
  useExamSession,
} from "@/features/exam-sessions/queries";
import { studentMonitoringQueryKeys } from "@/features/monitoring/queries";
import {
  calibrationStatusBadgeVariant,
  calibrationStatusLabel,
  monitoringStatusBadgeVariant,
  monitoringStatusLabel,
} from "@/features/monitoring/constants";
import type { Participant, MonitoringSession } from "@/types";

const SESSION_TONE: Record<
  ExamSessionStatus,
  "info" | "warning" | "success" | "danger"
> = {
  scheduled: "info",
  running: "warning",
  finished: "success",
  cancelled: "danger",
};

const PARTICIPANT_STATUS_LABELS: Record<string, string> = {
  invited: "Invited",
  joined: "Joined",
  submitted: "Submitted",
  absent: "Absent",
};

export function StudentSessionDetail({ sessionId }: { sessionId: string }) {
  const queryClient = useQueryClient();
  const query = useExamSession(sessionId);
  const [participant, setParticipant] = useState<Participant | null>(null);
  const [monitoring, setMonitoring] = useState<MonitoringSession | null>(null);
  const [monitoringError, setMonitoringError] = useState<string | null>(null);
  const [confirmStop, setConfirmStop] = useState(false);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [lastObservations, setLastObservations] = useState<Record<
    string,
    unknown
  > | null>(null);
  const [noticeAcknowledged, setNoticeAcknowledged] = useState(false);
  const [noticeLoading, setNoticeLoading] = useState(false);
  const [noticeError, setNoticeError] = useState<string | null>(null);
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
    let active = true;
    setNoticeLoading(true);
    setNoticeError(null);
    monitoringApi
      .getNoticeAcknowledgement(sessionId)
      .then((data) => {
        if (!active) return;
        setNoticeAcknowledged(data.acknowledged);
      })
      .catch((error) => {
        if (!active) return;
        setNoticeError(getApiErrorMessage(error));
        setNoticeAcknowledged(false);
      })
      .finally(() => {
        if (active) setNoticeLoading(false);
      });
    return () => {
      active = false;
    };
  }, [sessionId]);

  useEffect(() => {
    return () => {
      stopCamera();
    };
  }, []);

  const backButton = (
    <Button asChild variant="secondary" size="sm">
      <Link href="/student/exams">
        <ArrowLeft className="mr-2 h-4 w-4" aria-hidden="true" />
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
  const workerAvailable = monitoring?.worker_available === true;

  return (
    <div className="space-y-6">
      <div>{backButton}</div>

      <PageHeader
        title={`Exam session ${shortId(session.id)}`}
        description="Review the schedule, join the session, and manage camera detection."
        actions={
          <StatusBadge tone={SESSION_TONE[session.status] ?? "neutral"}>
            {examSessionStatusLabel(session.status)}
          </StatusBadge>
        }
      />

      {terminal && (
        <AlertMessage>
          This session is {examSessionStatusLabel(session.status).toLowerCase()}.
          No further actions are available.
        </AlertMessage>
      )}

      <div className="grid gap-5 xl:grid-cols-[1fr_1.05fr]">
        <div className="space-y-5">
          <Card>
            <CardHeader className="flex items-center gap-2.5">
              <CalendarClock className="h-4 w-4 text-primary" aria-hidden="true" />
              <CardTitle>Session details</CardTitle>
            </CardHeader>
            <CardContent>
              <dl className="grid gap-x-6 gap-y-4 sm:grid-cols-2">
                <div className="sm:col-span-2">
                  <dt className="text-xs font-medium text-secondary">
                    Session ID
                  </dt>
                  <dd className="mt-1 break-all font-mono text-xs text-foreground">
                    {session.id}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs font-medium text-secondary">
                    Scheduled start
                  </dt>
                  <dd className="mt-1 text-sm font-medium text-foreground">
                    {formatDateTime(session.scheduled_start)}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs font-medium text-secondary">
                    Scheduled end
                  </dt>
                  <dd className="mt-1 text-sm font-medium text-foreground">
                    {formatDateTime(session.scheduled_end)}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs font-medium text-secondary">
                    Started at
                  </dt>
                  <dd className="mt-1 text-sm text-foreground">
                    {formatDateTime(session.started_at)}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs font-medium text-secondary">
                    Ended at
                  </dt>
                  <dd className="mt-1 text-sm text-foreground">
                    {formatDateTime(session.ended_at)}
                  </dd>
                </div>
                <div className="sm:col-span-2">
                  <dt className="text-xs font-medium text-secondary">Exam</dt>
                  <dd className="mt-1 text-sm text-secondary">
                    Exam details and question content are not available in this
                    version. Your session uses exam reference{" "}
                    <span className="break-all font-mono text-xs text-foreground">
                      {session.exam_id}
                    </span>
                    .
                  </dd>
                </div>
              </dl>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="flex items-center gap-2.5">
              <CheckCircle2 className="h-4 w-4 text-primary" aria-hidden="true" />
              <CardTitle>Participation</CardTitle>
              <CardDescription className="sr-only">
                Join status and session actions
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              {participant ? (
                <div className="flex flex-wrap items-center gap-2 text-sm text-secondary">
                  <span>Join status:</span>
                  <StatusBadge
                    tone={
                      participant.join_status === "joined"
                        ? "success"
                        : participant.join_status === "submitted"
                          ? "info"
                          : participant.join_status === "absent"
                            ? "danger"
                            : "neutral"
                    }
                  >
                    {PARTICIPANT_STATUS_LABELS[participant.join_status] ??
                      participant.join_status}
                  </StatusBadge>
                  {participant.submitted_at && (
                    <span className="text-xs">
                      Submitted {formatDateTime(participant.submitted_at)}
                    </span>
                  )}
                </div>
              ) : (
                <p className="text-sm leading-6 text-secondary">
                  Join status is not loaded until you join or submit. If you
                  already joined, your saved record is still used by the
                  monitoring worker.
                </p>
              )}

              {!terminal && (
                <div className="flex flex-wrap gap-2">
                  {canJoin && (
                    <Button
                      onClick={() => joinMutation.mutate()}
                      disabled={busy}
                    >
                      {joinMutation.isPending ? "Joining…" : "Join exam session"}
                    </Button>
                  )}
                  {canSubmit && (
                    <Button
                      variant={
                        participant?.join_status === "submitted"
                          ? "secondary"
                          : "primary"
                      }
                      onClick={() => submitMutation.mutate()}
                      disabled={busy || participant?.join_status === "submitted"}
                    >
                      {participant?.join_status === "submitted"
                        ? "Submitted"
                        : submitMutation.isPending
                          ? "Submitting…"
                          : "Submit exam session"}
                    </Button>
                  )}
                </div>
              )}

              {!terminal && !participant && (
                <p className="text-xs leading-5 text-secondary">
                  Use the join action first. After you join, the submit action
                  appears in this card.
                </p>
              )}
            </CardContent>
          </Card>
        </div>

        <Card>
          <CardHeader className="flex items-center gap-2.5">
            <Camera className="h-4 w-4 text-primary" aria-hidden="true" />
            <div>
              <CardTitle>Monitoring notice (version 1)</CardTitle>
            </div>
          </CardHeader>
          <CardContent className="space-y-3 text-sm text-secondary">
            <p>
              Monitoring is used to support exam integrity. Your browser camera
              is accessed only after you start monitoring. Frames are processed
              in memory and are not stored as raw images by the current
              implementation. Observations such as face count, head position,
              gaze, and mouth movement may be recorded. Authorized supervisors
              and administrators can access monitoring records. Automated
              observations are not proof of misconduct; supervisor review is a
              separate human process. Retention policy and support/dispute
              procedures are not yet provided by the institution.
            </p>
            <label className="flex items-start gap-2 text-sm text-foreground">
              <input
                type="checkbox"
                checked={noticeAcknowledged}
                disabled={noticeLoading || noticeAcknowledged}
                onChange={async (event) => {
                  if (!event.target.checked) return;
                  setNoticeError(null);
                  try {
                    await monitoringApi.acknowledgeNotice(
                      sessionId,
                      "1"
                    );
                    setNoticeAcknowledged(true);
                  } catch (error) {
                    setNoticeError(getApiErrorMessage(error));
                    setNoticeAcknowledged(false);
                  }
                }}
                className="mt-1"
              />
              <span>
                I acknowledge this monitoring notice. This is not browser camera
                permission and is not legal consent.
              </span>
            </label>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex items-center gap-2.5">
            <Camera className="h-4 w-4 text-primary" aria-hidden="true" />
            <div>
              <CardTitle>Camera &amp; monitoring</CardTitle>
              <CardDescription>
                Start monitoring to turn on your camera and send frames to the
                detection worker.
              </CardDescription>
            </div>
          </CardHeader>
          <CardContent className="space-y-5">
            {monitoring && (
              <dl className="grid gap-4 rounded-lg border border-border bg-slate-50/70 p-4 sm:grid-cols-2">
                <div>
                  <dt className="text-xs font-medium text-secondary">
                    Persisted monitoring status
                  </dt>
                  <dd className="mt-1.5">
                    <StatusBadge
                      tone={monitoringStatusBadgeVariant(monitoring.status)}
                    >
                      {monitoringStatusLabel(monitoring.status)}
                    </StatusBadge>
                  </dd>
                </div>
                <div>
                  <dt className="text-xs font-medium text-secondary">
                    Calibration status
                  </dt>
                  <dd className="mt-1.5">
                    <StatusBadge
                      tone={calibrationStatusBadgeVariant(
                        monitoring.calibration_status
                      )}
                    >
                      {calibrationStatusLabel(monitoring.calibration_status)}
                    </StatusBadge>
                  </dd>
                </div>
                <div>
                  <dt className="text-xs font-medium text-secondary">
                    Worker availability
                  </dt>
                  <dd className="mt-1 text-sm font-medium text-foreground">
                    {workerAvailable ? "Available" : "Unavailable"}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs font-medium text-secondary">
                    Worker state
                  </dt>
                  <dd className="mt-1 break-all font-mono text-xs text-foreground">
                    {monitoring.worker_state || "unknown"}
                  </dd>
                </div>
                <div className="sm:col-span-2">
                  <dt className="text-xs font-medium text-secondary">
                    Monitoring started
                  </dt>
                  <dd className="mt-1 text-sm text-foreground">
                    {monitoring.started_at
                      ? formatDateTime(monitoring.started_at)
                      : "Not started"}
                  </dd>
                </div>
              </dl>
            )}

            <div className="overflow-hidden rounded-lg border border-border bg-slate-900">
              <video
                ref={videoRef}
                autoPlay
                playsInline
                muted
                className={
                  capturing
                    ? "aspect-video w-full bg-slate-900"
                    : "hidden"
                }
              />
              <canvas ref={canvasRef} className="hidden" />
              {!capturing && (
                <div className="flex aspect-video w-full flex-col items-center justify-center gap-2 px-5 text-center">
                  <Camera className="h-6 w-6 text-slate-400" aria-hidden="true" />
                  <p className="text-sm font-medium text-slate-200">
                    Camera preview is off
                  </p>
                  <p className="max-w-xs text-xs leading-5 text-slate-400">
                    The preview appears here only after monitoring starts and
                    the worker is running.
                  </p>
                </div>
              )}
            </div>

            {capturing && (
              <p className="text-xs text-secondary" role="status">
                Camera preview is on. Sending a frame to the detector every 2
                seconds.
              </p>
            )}

            {cameraError && (
              <AlertMessage tone="danger" role="alert">
                {cameraError}
              </AlertMessage>
            )}

            {lastObservations && (
              <div className="rounded-lg border border-border bg-slate-50/70 px-4 py-3 text-xs text-secondary">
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
                    /
                    {String(
                      (lastObservations.calibration as Record<string, unknown>)
                        .required ?? 0
                    )}
                  </p>
                ) : null}
              </div>
            )}

            {monitoringError && (
              <AlertMessage tone="danger" role="alert">
                {monitoringError}
              </AlertMessage>
            )}

            <div className="flex flex-wrap gap-2">
              <Button
                onClick={() => startMonitoringMutation.mutate()}
                disabled={busy || !noticeAcknowledged}
              >
                <Play className="mr-2 h-4 w-4" aria-hidden="true" />
                {startMonitoringMutation.isPending
                  ? "Starting…"
                  : monitoring
                    ? "Refresh monitoring"
                    : "Start monitoring"}
              </Button>
              {monitoring &&
                monitoring.status !== "ended" &&
                monitoring.status !== "failed" && (
                  <Button
                    variant="secondary"
                    onClick={() => setConfirmStop(true)}
                    disabled={busy}
                  >
                    <Square className="mr-2 h-4 w-4" aria-hidden="true" />
                    Stop monitoring
                  </Button>
                )}
            </div>

            <AlertMessage>
              Start monitoring only works while a monitoring worker is running.
              Your camera preview stays on this page. Staff see saved
              observations and states, not a live video stream.
            </AlertMessage>
          </CardContent>
        </Card>
      </div>

      <ConfirmDialog
        open={confirmStop}
        onOpenChange={(open) => {
          if (!open) setConfirmStop(false);
        }}
        title="Stop monitoring"
        description="Stop the monitoring session and camera capture for this exam session? You can start it again if the worker is available."
        confirmLabel="Stop monitoring"
        destructive
        loading={stopMonitoringMutation.isPending}
        onConfirm={() => stopMonitoringMutation.mutate()}
      />
    </div>
  );
}

export { StudentSessionDetail as StudentExamDetail };
export { StudentSessionDetail as StudentExamSessionDetail };
