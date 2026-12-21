"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  ArrowLeft,
  CalendarClock,
  Camera,
  CheckCircle2,
  Play,
  Square,
  Volume2,
  VolumeX,
} from "lucide-react";
import { StatusBadge } from "@/components/ui/status-badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { DetailItem, DetailList } from "@/components/ui/detail-list";
import { PageHeader } from "@/components/ui/page-header";
import { AlertMessage } from "@/components/feedback/alert-message";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { examSessionsApi, monitoringApi } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime, shortId } from "@/lib/format";
import { participantStatusLabel } from "@/features/participants/constants";
import {
  examSessionStatusLabel,
  examSessionStatusTone,
} from "@/features/exam-sessions/constants";
import {
  studentExamSessionsQueryKeys,
  useExamSession,
} from "@/features/exam-sessions/queries";
import { studentMonitoringQueryKeys } from "@/features/monitoring/queries";
import {
  calibrationStatusBadgeVariant,
  calibrationStatusLabel,
  eventTypeLabel,
  monitoringStatusBadgeVariant,
  monitoringStatusLabel,
} from "@/features/monitoring/constants";
import type { Participant, MonitoringSession } from "@/types";

function speakWarning(
  events: string[],
  lastSpokenAtRef: React.MutableRefObject<number>
) {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
  const nowMs = Date.now();
  if (nowMs - lastSpokenAtRef.current <= 4000) return;
  lastSpokenAtRef.current = nowMs;
  const utterance = new SpeechSynthesisUtterance(
    `Warning: ${events.map((e) => eventTypeLabel(e)).join(", ")}`
  );
  utterance.rate = 1.05;
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(utterance);
}

export function StudentSessionDetail({ sessionId }: { sessionId: string }) {
  const queryClient = useQueryClient();
  const query = useExamSession(sessionId);
  const [participant, setParticipant] = useState<Participant | null>(null);
  const [joinError, setJoinError] = useState<string | null>(null);
  const [monitoring, setMonitoring] = useState<MonitoringSession | null>(null);
  const [monitoringError, setMonitoringError] = useState<string | null>(null);
  const [confirmStop, setConfirmStop] = useState(false);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [lastObservations, setLastObservations] = useState<Record<
    string,
    unknown
  > | null>(null);
  const [recentDetections, setRecentDetections] = useState<
    Array<{ id: string; time: string; events: string[]; snapshot?: string }>
  >([]);
  const [voiceAlerts, setVoiceAlerts] = useState(true);
  const voiceAlertsRef = useRef(true);
  const lastSpokenAtRef = useRef(0);
  const [noticeAckOverride, setNoticeAckOverride] = useState(false);
  const [noticeAckError, setNoticeAckError] = useState<string | null>(null);
  const [capturing, setCapturing] = useState(false);

  const noticeQuery = useQuery({
    queryKey: ["student", "monitoring-notice", sessionId],
    queryFn: () => monitoringApi.getNoticeAcknowledgement(sessionId),
  });
  const noticeAcknowledged =
    noticeAckOverride || (noticeQuery.data?.acknowledged ?? false);
  const noticeLoading = noticeQuery.isLoading;
  const noticeError =
    noticeAckError ??
    (noticeQuery.isError ? getApiErrorMessage(noticeQuery.error) : null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const intervalRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const inFlightRef = useRef(false);

  const joinMutation = useMutation({
    mutationFn: () => examSessionsApi.join(sessionId),
    onSuccess: (data) => {
      setParticipant(data);
      setJoinError(null);
      toast.success("Joined exam session.");
      void queryClient.invalidateQueries({
        queryKey: studentExamSessionsQueryKeys.all,
      });
    },
    onError: (error) => {
      const message = getApiErrorMessage(error);
      setJoinError(message);
      toast.error(message);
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
      clearTimeout(intervalRef.current);
      intervalRef.current = null;
    }
    inFlightRef.current = false;
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    if (videoRef.current) videoRef.current.srcObject = null;
    setCapturing(false);
  };

  const scheduleNextCapture = (delayMs: number) => {
    if (!streamRef.current) return;
    if (intervalRef.current) clearTimeout(intervalRef.current);
    intervalRef.current = setTimeout(() => {
      void captureFrame();
    }, delayMs);
  };

  const captureFrame = async () => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (!video || !canvas || !monitoring || !streamRef.current) return;
    if (inFlightRef.current) {
      scheduleNextCapture(500);
      return;
    }
    if (video.readyState < 2) {
      scheduleNextCapture(400);
      return;
    }
    inFlightRef.current = true;
    let nextDelay = 1000;
    try {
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
      const result = await monitoringApi.submitFrame(monitoring.id, blob);
      setLastObservations(result);
      const events = Array.isArray(result.recorded_events)
        ? (result.recorded_events as string[])
        : [];
      if (events.length > 0) {
        const snapshot = canvas.toDataURL("image/jpeg", 0.5);
        const nowLabel = new Date().toLocaleTimeString([], {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
        });
        setRecentDetections((prev) => [
          {
            id: `${Date.now()}-${Math.random()}`,
            time: nowLabel,
            events,
            snapshot,
          },
          ...prev.slice(0, 4),
        ]);
        if (voiceAlertsRef.current) {
          speakWarning(events, lastSpokenAtRef);
        }
      }
      const cal = result.calibration as
        | { calibrated?: boolean; samples?: number; required?: number }
        | undefined;
      if (cal && typeof cal === "object") {
        const isCalibrated = cal.calibrated === true;
        nextDelay = isCalibrated ? 1000 : 400;
        setMonitoring((prev) =>
          prev
            ? {
                ...prev,
                calibration_status: isCalibrated ? "calibrated" : "collecting",
                status: isCalibrated ? "monitoring" : "calibrating",
              }
            : prev
        );
      }
    } catch (error) {
      setCameraError(getApiErrorMessage(error));
    } finally {
      inFlightRef.current = false;
      scheduleNextCapture(nextDelay);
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
      scheduleNextCapture(400);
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
          <StatusBadge tone={examSessionStatusTone(session.status)}>
            {examSessionStatusLabel(session.status)}
          </StatusBadge>
        }
      />

      {terminal ? (
        <AlertMessage>
          This session is {examSessionStatusLabel(session.status).toLowerCase()}.
          No further actions are available.
        </AlertMessage>
      ) : (
        <ol
          aria-label="Session steps"
          className="grid gap-3 rounded-lg border border-border bg-surface p-4 sm:grid-cols-3"
        >
          {[
            {
              step: 1,
              label: "Acknowledge notice",
              done: noticeAcknowledged,
            },
            {
              step: 2,
              label: "Start monitoring",
              done:
                monitoring?.status === "monitoring" ||
                monitoring?.status === "ended",
            },
            {
              step: 3,
              label: "Submit session",
              done: participant?.join_status === "submitted",
            },
          ].map((item) => (
            <li key={item.step} className="flex items-center gap-2.5 text-sm">
              <span
                className={
                  item.done
                    ? "flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary text-xs font-semibold text-white"
                    : "flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-border bg-accent text-xs font-semibold text-secondary"
                }
              >
                {item.step}
              </span>
              <span
                className={
                  item.done
                    ? "font-medium text-foreground"
                    : "text-secondary"
                }
              >
                {item.label}
              </span>
            </li>
          ))}
        </ol>
      )}

      <div className="grid gap-5 xl:grid-cols-[1fr_1.05fr]">
        <div className="space-y-5">
          <Card>
            <CardHeader className="flex items-center gap-2.5">
              <CalendarClock className="h-4 w-4 text-primary" aria-hidden="true" />
              <CardTitle>Session details</CardTitle>
            </CardHeader>
            <CardContent>
              <DetailList>
                <DetailItem label="Session ID" mono wide>
                  {session.id}
                </DetailItem>
                <DetailItem label="Scheduled start">
                  {formatDateTime(session.scheduled_start)}
                </DetailItem>
                <DetailItem label="Scheduled end">
                  {formatDateTime(session.scheduled_end)}
                </DetailItem>
                <DetailItem label="Started at">
                  {formatDateTime(session.started_at)}
                </DetailItem>
                <DetailItem label="Ended at">
                  {formatDateTime(session.ended_at)}
                </DetailItem>
                <DetailItem label="Exam reference" mono wide>
                  {session.exam_id}
                </DetailItem>
              </DetailList>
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
                    {participantStatusLabel(participant.join_status)}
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

              {joinError && (
                <AlertMessage tone="danger" role="alert">
                  {joinError}
                </AlertMessage>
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
            {noticeError && (
              <AlertMessage tone="danger" role="alert">
                {noticeError}
              </AlertMessage>
            )}
            <label className="flex items-start gap-2 text-sm text-foreground">
              <Checkbox
                checked={noticeAcknowledged}
                disabled={noticeLoading || noticeAcknowledged}
                onChange={async (event) => {
                  if (!event.target.checked) return;
                  setNoticeAckError(null);
                  try {
                    await monitoringApi.acknowledgeNotice(
                      sessionId,
                      "1"
                    );
                    setNoticeAckOverride(true);
                    void queryClient.invalidateQueries({
                      queryKey: ["student", "monitoring-notice", sessionId],
                    });
                  } catch (error) {
                    setNoticeAckError(getApiErrorMessage(error));
                    setNoticeAckOverride(false);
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
          <CardHeader className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <Camera className="h-4 w-4 text-primary" aria-hidden="true" />
              <div>
                <CardTitle>Camera &amp; monitoring</CardTitle>
                <CardDescription>
                  Start monitoring to turn on your camera and send frames to the
                  detection worker.
                </CardDescription>
              </div>
            </div>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => {
                setVoiceAlerts((prev) => {
                  const next = !prev;
                  voiceAlertsRef.current = next;
                  return next;
                });
              }}
              aria-pressed={voiceAlerts}
              title={voiceAlerts ? "Mute voice alerts" : "Enable voice alerts"}
            >
              {voiceAlerts ? (
                <Volume2 className="mr-1.5 h-4 w-4" aria-hidden="true" />
              ) : (
                <VolumeX className="mr-1.5 h-4 w-4" aria-hidden="true" />
              )}
              {voiceAlerts ? "Voice on" : "Muted"}
            </Button>
          </CardHeader>
          <CardContent className="space-y-5">
            {monitoring && (
              <div className="rounded-lg border border-border bg-accent/50 p-4">
                <DetailList>
                  <DetailItem label="Monitoring status">
                    <StatusBadge
                      tone={monitoringStatusBadgeVariant(monitoring.status)}
                    >
                      {monitoringStatusLabel(monitoring.status)}
                    </StatusBadge>
                  </DetailItem>
                  <DetailItem label="Camera check">
                    <StatusBadge
                      tone={calibrationStatusBadgeVariant(
                        monitoring.calibration_status
                      )}
                    >
                      {calibrationStatusLabel(monitoring.calibration_status)}
                    </StatusBadge>
                  </DetailItem>
                  <DetailItem label="Monitoring service">
                    {workerAvailable ? "Available" : "Unavailable"}
                  </DetailItem>
                  <DetailItem label="Monitoring state">
                    {monitoring.worker_state === "running"
                      ? "Active"
                      : monitoring.worker_state || "Inactive"}
                  </DetailItem>
                  <DetailItem label="Monitoring started" wide>
                    {monitoring.started_at
                      ? formatDateTime(monitoring.started_at)
                      : "Not started"}
                  </DetailItem>
                </DetailList>
              </div>
            )}

            <div className="relative overflow-hidden rounded-lg border border-border bg-sidebar">
              <video
                ref={videoRef}
                autoPlay
                playsInline
                muted
                className={
                  capturing
                    ? "aspect-video w-full bg-sidebar object-cover"
                    : "hidden"
                }
              />
              <canvas ref={canvasRef} className="hidden" />
              {capturing && (
                (() => {
                  const activeAlerts =
                    Array.isArray(lastObservations?.active_states) &&
                    (lastObservations.active_states as string[]).length > 0
                      ? (lastObservations.active_states as string[])
                      : Array.isArray(lastObservations?.recorded_events)
                        ? (lastObservations.recorded_events as string[])
                        : [];
                  const hasAlert = activeAlerts.length > 0;
                  return (
                    <div className="pointer-events-none absolute left-3 top-3 flex items-center gap-2 rounded-full bg-sidebar/85 px-3 py-1 text-xs font-medium text-white shadow-subtle backdrop-blur-sm">
                      <span
                        className={
                          hasAlert
                            ? "h-2 w-2 animate-pulse rounded-full bg-danger"
                            : monitoring?.calibration_status === "calibrated"
                              ? "h-2 w-2 rounded-full bg-success"
                              : "h-2 w-2 animate-pulse rounded-full bg-warning"
                        }
                        aria-hidden="true"
                      />
                      <span>
                        {hasAlert
                          ? activeAlerts.map((e) => eventTypeLabel(e)).join(" · ")
                          : monitoring?.calibration_status === "calibrated"
                            ? "Monitoring active"
                            : "Calibrating baseline…"}
                      </span>
                    </div>
                  );
                })()
              )}
              {!capturing && (
                <div className="flex aspect-video w-full flex-col items-center justify-center gap-2 px-5 text-center">
                  <Camera className="h-6 w-6 text-sidebar-muted" aria-hidden="true" />
                  <p className="text-sm font-medium text-sidebar-foreground">
                    Camera preview is off
                  </p>
                  <p className="max-w-xs text-xs leading-5 text-sidebar-muted">
                    The preview appears here only after monitoring starts and
                    the monitoring service is active.
                  </p>
                </div>
              )}
            </div>

            {capturing && (
              <p className="text-xs text-secondary" role="status">
                Camera preview is active.{" "}
                {monitoring?.calibration_status === "calibrated"
                  ? "Checking frames every second."
                  : "Calibrating baseline — please look straight at the screen."}
              </p>
            )}

            {cameraError && (
              <AlertMessage tone="danger" role="alert">
                {cameraError}
              </AlertMessage>
            )}

            {lastObservations && (
              <div className="space-y-2 rounded-lg border border-border bg-accent/50 px-4 py-3 text-xs text-secondary">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="font-medium text-foreground">Live detection</p>
                  <span>
                    Faces: {String(lastObservations.face_count ?? "unknown")}
                  </span>
                </div>
                {lastObservations.calibration &&
                typeof lastObservations.calibration === "object" ? (
                  (() => {
                    const cal = lastObservations.calibration as Record<
                      string,
                      unknown
                    >;
                    const samples = Number(cal.samples ?? 0);
                    const required = Number(cal.required ?? 0);
                    const calibrated =
                      cal.calibrated === true ||
                      (required > 0 && samples >= required);
                    const pct =
                      required > 0
                        ? Math.min(100, Math.round((samples / required) * 100))
                        : 0;
                    return (
                      <div className="space-y-1.5">
                        <p>
                          {calibrated
                            ? "Camera check: Ready"
                            : `Camera check: Calibrating (${samples}/${required}) — look straight at the screen.`}
                        </p>
                        {!calibrated && required > 0 && (
                          <div className="h-1.5 w-full overflow-hidden rounded-full bg-border">
                            <div
                              className="h-full rounded-full bg-primary transition-all duration-fast"
                              style={{ width: `${pct}%` }}
                            />
                          </div>
                        )}
                      </div>
                    );
                  })()
                ) : null}
                {recentDetections.length > 0 && (
                  <ul className="space-y-2 border-t border-border pt-2">
                    {recentDetections.map((entry) => (
                      <li
                        key={entry.id}
                        className="flex items-center justify-between gap-3 text-danger"
                      >
                        <div className="flex min-w-0 items-center gap-2.5">
                          {entry.snapshot && (
                            // eslint-disable-next-line @next/next/no-img-element
                            <img
                              src={entry.snapshot}
                              alt="Detected event snapshot"
                              className="h-9 w-12 shrink-0 rounded border border-border object-cover"
                            />
                          )}
                          <span className="truncate font-medium">
                            {entry.events
                              .map((e) => eventTypeLabel(e))
                              .join(", ")}
                          </span>
                        </div>
                        <span className="shrink-0 text-[11px] text-secondary">
                          {entry.time}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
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

            <p className="text-xs leading-5 text-secondary">
              Your camera preview stays on this page. Automated observations are
              reviewed by a supervisor.
            </p>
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
