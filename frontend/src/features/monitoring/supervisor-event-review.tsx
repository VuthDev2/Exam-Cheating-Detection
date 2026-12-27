"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import type { ColumnDef } from "@tanstack/react-table";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download, Loader2, RefreshCw } from "lucide-react";
import { downloadEventsCsv } from "@/lib/csv";
import { toast } from "sonner";
import { DataTable } from "@/components/data-table/data-table";
import { EmptyState } from "@/components/feedback/empty-state";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { AlertMessage } from "@/components/feedback/alert-message";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { StatusBadge } from "@/components/ui/status-badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { PageHeader } from "@/components/ui/page-header";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { getApiErrorMessage } from "@/lib/api/errors";
import { cn } from "@/lib/utils";
import { monitoringApi } from "@/lib/api";
import { formatDate, formatDateTime, shortId } from "@/lib/format";
import {
  useExamOptions,
  useExamSession,
} from "@/features/exam-sessions/queries";
import { useExam } from "@/features/exams/queries";
import { useParticipantMap } from "@/features/monitoring/use-participant-map";
import { EventDetailDialog } from "@/features/monitoring/event-detail-dialog";
import {
  EVENT_TYPES,
  REVIEW_DECISIONS,
  REVIEW_DECISION_LABELS,
  eventTypeLabel,
  monitoringStatusBadgeVariant,
  monitoringStatusLabel,
  reviewDecisionBadgeVariant,
  reviewDecisionLabel,
} from "@/features/monitoring/constants";
import {
  EVENTS_PAGE_SIZE,
  monitoringQueryKeys,
  useMonitoringEvents,
  useMonitoringExamSessionOptions,
  useMonitoringReviews,
  useMonitoringSession,
  useMonitoringSessionOptions,
} from "@/features/monitoring/queries";
import type {
  MonitoringEvent,
  MonitoringEventType,
  ReviewDecision,
  SupervisorReview,
} from "@/types";
import type { MonitoringEventReviewFilter } from "@/lib/api";

const REVIEW_DECISION_HINTS: Record<ReviewDecision, string> = {
  no_issue: "The observation does not need follow-up.",
  needs_attention: "A supervisor should follow up on this observation.",
  inconclusive: "The available evidence is not enough to decide.",
};

export function SupervisorEventReview({
  initialExamSessionId,
  initialMonitoringSessionId,
}: {
  initialExamSessionId?: string;
  initialMonitoringSessionId?: string;
}) {
  const queryClient = useQueryClient();
  const [examSessionId, setExamSessionId] = useState<string | undefined>(
    initialExamSessionId
  );
  const [monitoringSessionId, setMonitoringSessionId] = useState<
    string | undefined
  >(initialMonitoringSessionId);
  const [page, setPage] = useState(1);
  const [eventType, setEventType] = useState<
    MonitoringEventType | undefined
  >();
  const [reviewFilter, setReviewFilter] =
    useState<MonitoringEventReviewFilter>("all");
  const [detailEvent, setDetailEvent] = useState<MonitoringEvent | null>(null);
  const [reviewEvent, setReviewEvent] = useState<MonitoringEvent | null>(null);
  const [reviewDecision, setReviewDecision] = useState<
    "no_issue" | "needs_attention" | "inconclusive"
  >("no_issue");
  const [reviewNotes, setReviewNotes] = useState("");
  const [reviewError, setReviewError] = useState<string | null>(null);
  const [confirmReview, setConfirmReview] = useState(false);

  const examSessionOptions = useMonitoringExamSessionOptions();
  const examOptions = useExamOptions();
  const sessionOptions = useMonitoringSessionOptions(examSessionId);
  const selectedSessionQuery = useMonitoringSession(monitoringSessionId);
  const eventsQuery = useMonitoringEvents(monitoringSessionId, {
    page,
    eventType,
    reviewStatus: reviewFilter,
    prioritizeUnreviewed: true,
  });
  const reviewsQuery = useMonitoringReviews(monitoringSessionId);
  const participantMap = useParticipantMap(examSessionId);
  const examSessionQuery = useExamSession(examSessionId);

  const session = selectedSessionQuery.data;
  const participant = session
    ? participantMap.participantsById.get(session.participant_id)
    : undefined;
  const exam = useExam(examSessionQuery.data?.exam_id);

  const examTitles = useMemo(() => {
    const map = new Map<string, string>();
    for (const item of examOptions.data ?? []) {
      map.set(item.id, item.title);
    }
    return map;
  }, [examOptions.data]);

  const participantLabel = useMemo(() => {
    if (participant) {
      return (
        participant.student_name ??
        participantMap.studentNames.get(participant.student_id) ??
        `Student ${shortId(participant.student_id)}`
      );
    }
    if (session) return `Participant ${shortId(session.participant_id)}`;
    return "Not available";
  }, [participant, participantMap.studentNames, session]);

  const examTitle = exam.data?.title;
  const examSessionLabel = examSessionQuery.data
    ? `${examTitle ?? shortId(examSessionQuery.data.exam_id)} · ${shortId(examSessionQuery.data.id)}`
    : examSessionId
      ? shortId(examSessionId)
      : "Context not provided";

  const reviewsByEvent = useMemo(() => {
    const map = new Map<string, SupervisorReview[]>();
    for (const review of reviewsQuery.data?.items ?? []) {
      if (!review.monitoring_event_id) continue;
      const current = map.get(review.monitoring_event_id) ?? [];
      current.push(review);
      map.set(review.monitoring_event_id, current);
    }
    return map;
  }, [reviewsQuery.data]);

  const columns = useMemo<ColumnDef<MonitoringEvent>[]>(
    () => [
      {
        accessorKey: "event_type",
        header: "Event type",
        meta: { className: "hidden sm:table-cell" },
        cell: ({ row }) => (
          <StatusBadge tone="neutral" dot={false}>
            {eventTypeLabel(row.original.event_type)}
          </StatusBadge>
        ),
      },
      {
        accessorKey: "occurred_at",
        header: "Occurred at",
        meta: { className: "hidden lg:table-cell" },
        cell: ({ row }) => (
          <span className="whitespace-nowrap">
            {formatDateTime(row.original.occurred_at)}
          </span>
        ),
      },
      {
        accessorKey: "description",
        header: "Observation",
        cell: ({ row }) => (
          <span className="block max-w-[140px] break-words text-foreground lg:max-w-[130px] xl:max-w-[220px] 2xl:max-w-xs">
            {row.original.description}
          </span>
        ),
      },
      {
        id: "monitoring_session",
        header: "Monitoring session",
        meta: { className: "hidden 2xl:table-cell" },
        cell: () => (
          <span className="font-mono text-xs text-foreground">
            {shortId(monitoringSessionId ?? "")}
          </span>
        ),
      },
      {
        id: "participant",
        header: "Participant",
        meta: { className: "hidden 2xl:table-cell" },
        cell: () => <span className="text-foreground">{participantLabel}</span>,
      },
      {
        accessorKey: "confidence",
        header: "Confidence",
        meta: { className: "hidden 2xl:table-cell" },
        cell: ({ row }) =>
          row.original.confidence === null
            ? "Not provided"
            : row.original.confidence,
      },
      {
        accessorKey: "face_count",
        header: "Face count",
        meta: { className: "hidden 2xl:table-cell" },
        cell: ({ row }) =>
          row.original.face_count === null
            ? "Not available"
            : row.original.face_count,
      },
      {
        id: "review",
        header: "Supervisor review",
        meta: { className: "hidden xl:table-cell" },
        cell: ({ row }) => {
          const eventReviews = reviewsByEvent.get(row.original.id) ?? [];
          if (eventReviews.length === 0) {
            return (
              <StatusBadge tone="neutral" dot={false}>
                Not reviewed
              </StatusBadge>
            );
          }
          const latest = eventReviews[eventReviews.length - 1];
          return (
            <div>
              <StatusBadge tone={reviewDecisionBadgeVariant(latest.decision)}>
                {reviewDecisionLabel(latest.decision)}
              </StatusBadge>
              {eventReviews.length > 1 && (
                <p className="mt-1 text-xs text-secondary">
                  {eventReviews.length} review records
                </p>
              )}
            </div>
          );
        },
      },
      {
        id: "actions",
        header: "",
        meta: { className: "whitespace-nowrap" },
        cell: ({ row }) => (
          <div className="flex flex-col gap-2 lg:flex-row">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setDetailEvent(row.original)}
            >
              View
            </Button>
            <Button
              variant="primary"
              size="sm"
              onClick={() => {
                setReviewEvent(row.original);
                setReviewNotes("");
                setReviewDecision("no_issue");
                setReviewError(null);
              }}
            >
              Review
            </Button>
          </div>
        ),
      },
    ],
    [
      monitoringSessionId,
      participantLabel,
      reviewsByEvent,
    ]
  );

  const total = eventsQuery.data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / EVENTS_PAGE_SIZE));
  const allReviews = reviewsQuery.data?.items ?? [];

  const refresh = () => {
    void queryClient.invalidateQueries({
      queryKey: monitoringQueryKeys.all,
    });
  };

  const createReviewMutation = useMutation({
    mutationFn: () =>
      monitoringApi.createReview(monitoringSessionId as string, {
        decision: reviewDecision,
        monitoring_event_id: reviewEvent?.id ?? null,
        notes: reviewNotes.trim() ? reviewNotes.trim() : null,
      }),
  });

  const handleReviewSubmit = async () => {
    setReviewError(null);
    try {
      await createReviewMutation.mutateAsync();
      toast.success("Review submitted.");
      setConfirmReview(false);
      setReviewEvent(null);
      setReviewNotes("");
      setReviewDecision("no_issue");
      refresh();
    } catch (error) {
      const message = getApiErrorMessage(error);
      setReviewError(message);
      toast.error(message);
      setConfirmReview(false);
    }
  };

  const optionsTotal = examSessionOptions.data?.total ?? 0;
  const optionsShown = examSessionOptions.data?.items.length ?? 0;
  const selectedMonitoringOption = sessionOptions.data?.items.find(
    (item) => item.id === monitoringSessionId
  );

  const eventEmptyDescription =
    reviewFilter === "unreviewed"
      ? "All events match your filters or every event has a review."
      : reviewFilter === "reviewed"
        ? "No reviewed events match the selected filters."
        : eventType
          ? "No events match the selected event type for this monitoring session."
          : "The backend returned zero events for this monitoring session.";

  const detailHref = examSessionId
    ? `/supervisor/monitoring/${monitoringSessionId}?exam_session_id=${examSessionId}`
    : `/supervisor/monitoring/${monitoringSessionId}`;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Event review"
        description="Review persisted automated monitoring observations and separate supervisor review records."
        actions={
          <div className="flex items-center gap-2">
            {monitoringSessionId && (eventsQuery.data?.items?.length ?? 0) > 0 && (
              <Button
                variant="secondary"
                size="sm"
                onClick={() =>
                  downloadEventsCsv(
                    eventsQuery.data?.items ?? [],
                    reviewsByEvent,
                    monitoringSessionId
                  )
                }
              >
                <Download className="mr-2 h-3.5 w-3.5" aria-hidden="true" />
                Export CSV
              </Button>
            )}
            <Button variant="secondary" size="sm" onClick={refresh}>
              <RefreshCw className="mr-2 h-3.5 w-3.5" aria-hidden="true" />
              Refresh
            </Button>
          </div>
        }
      />

      <AlertMessage title="Events are automated observations, not proof of misconduct.">
        You can review a persisted event and submit a human decision. Human
        decisions appear separately as supervisor review records. Real-time
        updates are not available, so use Refresh to reload the data.
      </AlertMessage>

      <Card>
        <CardHeader>
          <CardTitle>Select a monitoring session</CardTitle>
          <CardDescription>
            The backend lists events per monitoring session, not globally.
            Choose an exam session, then a monitoring session.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-4 md:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="events-exam-session">Exam session</Label>
              <Select
                value={examSessionId || undefined}
                onValueChange={(value) => {
                  setExamSessionId(value);
                  setMonitoringSessionId(undefined);
                  setPage(1);
                  setEventType(undefined);
                  setReviewFilter("all");
                  setDetailEvent(null);
                }}
                disabled={examSessionOptions.isLoading}
              >
                <SelectTrigger id="events-exam-session">
                  <SelectValue placeholder="Select exam session" />
                </SelectTrigger>
                <SelectContent>
                  {(examSessionOptions.data?.items ?? []).map((item) => (
                    <SelectItem key={item.id} value={item.id}>
                      {examTitles.get(item.exam_id) ?? shortId(item.exam_id)} ·{" "}
                      {shortId(item.id)} · {formatDate(item.scheduled_start)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              {examSessionOptions.isError && (
                <p role="alert" className="text-sm text-danger">
                  {getApiErrorMessage(examSessionOptions.error)}
                </p>
              )}
              {optionsTotal > optionsShown && optionsShown > 0 && (
                <p className="text-xs text-secondary">
                  Showing the {optionsShown} most recent exam sessions of{" "}
                  {optionsTotal}.
                </p>
              )}
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="events-monitoring-session">
                Monitoring session
              </Label>
              <Select
                value={monitoringSessionId || undefined}
                onValueChange={(value) => {
                  setMonitoringSessionId(value);
                  setPage(1);
                  setEventType(undefined);
                  setReviewFilter("all");
                  setDetailEvent(null);
                }}
                disabled={!examSessionId || sessionOptions.isLoading}
              >
                <SelectTrigger id="events-monitoring-session">
                  <SelectValue placeholder="Select monitoring session" />
                </SelectTrigger>
                <SelectContent>
                  {(sessionOptions.data?.items ?? []).map((item) => (
                    <SelectItem key={item.id} value={item.id}>
                      {shortId(item.id)} · {monitoringStatusLabel(item.status)}{" "}
                      · {formatDate(item.created_at)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              {!examSessionId && (
                <p className="text-xs text-secondary">
                  Select an exam session first.
                </p>
              )}
              {sessionOptions.isError && (
                <p role="alert" className="text-sm text-danger">
                  {getApiErrorMessage(sessionOptions.error)}
                </p>
              )}
              {examSessionId &&
                sessionOptions.isSuccess &&
                (sessionOptions.data?.items.length ?? 0) === 0 && (
                  <p className="text-xs text-secondary">
                    This exam session has no monitoring sessions.
                  </p>
                )}
              {monitoringSessionId &&
                sessionOptions.isSuccess &&
                !selectedMonitoringOption &&
                !selectedSessionQuery.isLoading && (
                  <p className="text-xs text-secondary">
                    This monitoring session is not in the selected exam
                    session.
                  </p>
                )}
            </div>
          </div>

          {!monitoringSessionId ? (
            <EmptyState
              title="Select a monitoring session"
              description={
                examSessionId
                  ? "Choose a monitoring session to load its persisted events."
                  : "Select an exam session first, then choose a monitoring session to review its persisted events."
              }
            />
          ) : (
            <div className="space-y-2 rounded-md border border-border px-4 py-3">
              {selectedSessionQuery.isLoading ? (
                <p className="text-sm text-secondary">
                  Loading monitoring session…
                </p>
              ) : selectedSessionQuery.isError ? (
                <p role="alert" className="text-sm text-danger">
                  {getApiErrorMessage(selectedSessionQuery.error)}
                </p>
              ) : session ? (
                <>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-medium text-foreground">
                      Monitoring session {shortId(session.id)}
                    </span>
                    <StatusBadge
                      tone={monitoringStatusBadgeVariant(session.status)}
                    >
                      {monitoringStatusLabel(session.status)}
                    </StatusBadge>
                    <StatusBadge
                      tone={session.worker_available ? "success" : "neutral"}
                    >
                      Worker availability:{" "}
                      {session.worker_available ? "Available" : "Unavailable"}
                    </StatusBadge>
                    <span className="text-xs text-secondary">
                      Worker state:{" "}
                      <span className="font-mono text-foreground">
                        {session.worker_state || "unknown"}
                      </span>
                    </span>
                  </div>
                  <p className="text-sm text-secondary">
                    Participant:{" "}
                    <span className="text-foreground">
                      {participantMap.participantsQuery.isLoading
                        ? "Loading…"
                        : participantLabel}
                    </span>
                    {" · "}Exam session:{" "}
                    <span className="text-foreground">
                      {examSessionQuery.isLoading
                        ? "Loading…"
                        : examSessionLabel}
                    </span>
                  </p>
                  <div className="flex flex-wrap gap-2 pt-1">
                    <Button asChild variant="secondary" size="sm">
                      <Link
                        href={`/supervisor/monitoring/${session.id}?exam_session_id=${examSessionId ?? ""}`}
                      >
                        Open monitoring session
                      </Link>
                    </Button>
                    {participant && examSessionId && (
                      <Button asChild variant="secondary" size="sm">
                        <Link
                          prefetch={false}
                          href={`/supervisor/users/${participant.student_id}?exam_session_id=${examSessionId}`}
                        >
                          View student details
                        </Link>
                      </Button>
                    )}
                  </div>
                </>
              ) : (
                <p className="text-sm text-secondary">
                  Monitoring session details are not available.
                </p>
              )}
            </div>
          )}
        </CardContent>
      </Card>

      {monitoringSessionId && (
        <>
          <Card>
            <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
              <div>
                <CardTitle>Persisted events</CardTitle>
                <CardDescription>
                  Automated observations. Unreviewed events are listed first;
                  otherwise events stay in backend order (oldest first). Open an
                  observation for full details, or choose Review to record your
                  human assessment.
                </CardDescription>
              </div>
              <div className="flex w-full flex-col gap-3 sm:w-auto sm:flex-row sm:items-end">
                <div className="w-full sm:w-48">
                  <Label
                    htmlFor="event-review-filter"
                    className="mb-1.5 block text-xs"
                  >
                    Review status
                  </Label>
                  <Select
                    value={reviewFilter}
                    onValueChange={(value) => {
                      setReviewFilter(value as MonitoringEventReviewFilter);
                      setPage(1);
                    }}
                  >
                    <SelectTrigger id="event-review-filter">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="all">All events</SelectItem>
                      <SelectItem value="unreviewed">Unreviewed only</SelectItem>
                      <SelectItem value="reviewed">Reviewed only</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <div className="w-full sm:w-48">
                  <Label
                    htmlFor="event-type-filter"
                    className="mb-1.5 block text-xs"
                  >
                    Event type
                  </Label>
                  <Select
                    value={eventType ?? "all"}
                    onValueChange={(value) => {
                      setEventType(
                        value === "all"
                          ? undefined
                          : (value as MonitoringEventType)
                      );
                      setPage(1);
                    }}
                  >
                    <SelectTrigger id="event-type-filter">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="all">All event types</SelectItem>
                      {EVENT_TYPES.map((type) => (
                        <SelectItem key={type} value={type}>
                          {eventTypeLabel(type)}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
              </div>
            </CardHeader>
            <CardContent className="px-0 pb-0">
              <DataTable
                columns={columns}
                data={eventsQuery.data?.items ?? []}
                loading={eventsQuery.isLoading}
                error={
                  eventsQuery.isError
                    ? getApiErrorMessage(eventsQuery.error)
                    : null
                }
                onRetry={() => void eventsQuery.refetch()}
                emptyTitle="No persisted events"
                emptyDescription={eventEmptyDescription}
                page={page}
                pageCount={pageCount}
                onPageChange={setPage}
              />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Supervisor reviews (human decisions)</CardTitle>
              <CardDescription>
                Append-only human review records for this monitoring session.
                Read-only for administrators.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {reviewsQuery.isLoading ? (
                <LoadingState label="Loading supervisor reviews…" />
              ) : reviewsQuery.isError ? (
                <ErrorState
                  message={getApiErrorMessage(reviewsQuery.error)}
                  onRetry={() => void reviewsQuery.refetch()}
                />
              ) : allReviews.length === 0 ? (
                <EmptyState
                  title="No supervisor reviews recorded"
                  description="No human decision is recorded for this monitoring session."
                />
              ) : (
                <div className="divide-y divide-border">
                  {allReviews.map((review) => (
                    <div
                      key={review.id}
                      className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-start sm:justify-between"
                    >
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusBadge
                            tone={reviewDecisionBadgeVariant(
                              review.decision
                            )}
                          >
                            {reviewDecisionLabel(review.decision)}
                          </StatusBadge>
                          <span className="text-xs text-secondary">
                            {review.monitoring_event_id
                              ? `Event ${shortId(review.monitoring_event_id)}`
                              : "Session-level review"}
                          </span>
                          <span className="text-xs text-secondary">
                            {formatDateTime(review.created_at)}
                          </span>
                        </div>
                        <p className="text-sm text-foreground">
                          {review.notes || "No notes provided."}
                        </p>
                      </div>
                      <p className="break-all font-mono text-xs text-secondary">
                        Reviewer ID: {review.reviewer_id}
                      </p>
                    </div>
                  ))}
                </div>
              )}
              <p className="mt-4 text-xs text-secondary">
                Supervisors can submit human review decisions for events or
                sessions. Reviews are append-only records.
              </p>
            </CardContent>
          </Card>
        </>
      )}

      <Dialog
        open={reviewEvent !== null}
        onOpenChange={(open) => {
          if (!open) {
            setReviewEvent(null);
            setReviewError(null);
          }
        }}
      >
        <DialogContent className="max-h-[calc(100dvh-2rem)] max-w-xl overflow-y-auto">
          {reviewEvent && (
            <>
              <DialogHeader>
                <p className="text-xs font-semibold uppercase tracking-[0.12em] text-primary">
                  Human review
                </p>
                <DialogTitle>Review event</DialogTitle>
                <DialogDescription>
                  Record your assessment of this automated observation. This
                  does not label the student as cheating.
                </DialogDescription>
              </DialogHeader>

              <div className="space-y-3 rounded-lg border border-border bg-accent/50 p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge tone="neutral" dot={false}>
                    {eventTypeLabel(reviewEvent.event_type)}
                  </StatusBadge>
                  <span className="text-xs text-secondary">
                    {formatDateTime(reviewEvent.occurred_at)}
                  </span>
                </div>
                <p className="text-sm font-medium leading-6 text-foreground">
                  {reviewEvent.description}
                </p>
                <dl className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-3">
                  <div>
                    <dt className="text-secondary">Participant</dt>
                    <dd className="mt-0.5 text-foreground">{participantLabel}</dd>
                  </div>
                  <div>
                    <dt className="text-secondary">Confidence</dt>
                    <dd className="mt-0.5 text-foreground">
                      {reviewEvent.confidence === null
                        ? "Not provided"
                        : reviewEvent.confidence}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-secondary">Face count</dt>
                    <dd className="mt-0.5 text-foreground">
                      {reviewEvent.face_count === null
                        ? "Not available"
                        : reviewEvent.face_count}
                    </dd>
                  </div>
                </dl>
              </div>

              <div className="space-y-4">
                <fieldset className="space-y-2">
                  <legend className="text-sm font-medium text-foreground">
                    Decision
                  </legend>
                  <div className="grid gap-2 sm:grid-cols-3">
                    {REVIEW_DECISIONS.map((decision) => {
                      const selected = reviewDecision === decision;
                      return (
                        <label
                          key={decision}
                          className={cn(
                            "flex cursor-pointer items-start gap-2.5 rounded-lg border p-3 transition-colors has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-primary/30",
                            selected
                              ? "border-primary bg-primary-soft/60"
                              : "border-border bg-surface hover:border-border-strong"
                          )}
                        >
                          <input
                            type="radio"
                            name="review-decision"
                            value={decision}
                            checked={selected}
                            onChange={() => setReviewDecision(decision)}
                            className="mt-0.5 h-4 w-4 shrink-0 accent-primary"
                          />
                          <span className="min-w-0">
                            <span className="block text-sm font-medium text-foreground">
                              {REVIEW_DECISION_LABELS[decision]}
                            </span>
                            <span className="mt-0.5 block text-xs leading-5 text-secondary">
                              {REVIEW_DECISION_HINTS[decision]}
                            </span>
                          </span>
                        </label>
                      );
                    })}
                  </div>
                  <p className="text-xs leading-5 text-secondary">
                    Choose the outcome that best matches your review.
                    Decisions are human records, not cheating verdicts.
                  </p>
                </fieldset>
                <div className="space-y-1.5">
                  <Label htmlFor="review-notes">Notes (optional)</Label>
                  <Textarea
                    id="review-notes"
                    value={reviewNotes}
                    onChange={(event) => setReviewNotes(event.target.value)}
                    rows={4}
                    placeholder="Add context for this decision."
                  />
                  <p className="text-xs leading-5 text-secondary">
                    Notes are saved with the review record. A decision cannot be
                    deleted after submission.
                  </p>
                </div>
              </div>

              {reviewError && (
                <AlertMessage tone="danger" role="alert">
                  {reviewError}
                </AlertMessage>
              )}

              <DialogFooter>
                <Button
                  variant="secondary"
                  onClick={() => {
                    setReviewEvent(null);
                    setReviewError(null);
                  }}
                  disabled={createReviewMutation.isPending}
                >
                  Cancel
                </Button>
                <Button
                  variant="primary"
                  onClick={() => setConfirmReview(true)}
                  disabled={createReviewMutation.isPending}
                >
                  {createReviewMutation.isPending && (
                    <Loader2
                      className="mr-2 h-4 w-4 animate-spin"
                      aria-hidden="true"
                    />
                  )}
                  Submit review
                </Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={confirmReview}
        onOpenChange={setConfirmReview}
        title="Submit review"
        description="Submit this human review decision? Reviews are append-only."
        confirmLabel="Submit"
        loading={createReviewMutation.isPending}
        onConfirm={handleReviewSubmit}
      />

      <EventDetailDialog
        event={detailEvent}
        monitoringSessionId={monitoringSessionId ?? ""}
        participantLabel={participantLabel}
        examSessionLabel={examSessionLabel}
        monitoringDetailHref={detailHref}
        reviews={allReviews}
        onOpenChange={(open) => {
          if (!open) setDetailEvent(null);
        }}
      />
    </div>
  );
}

export { SupervisorEventReview as SupervisorEventReviews };
export { SupervisorEventReview as EventReview };
export { SupervisorEventReview as ReviewQueue };
