"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import type { ColumnDef } from "@tanstack/react-table";
import { useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  ClipboardList,
  Download,
  MessageSquareText,
  RefreshCw,
} from "lucide-react";
import { downloadEventsCsv } from "@/lib/csv";
import { MetricCard } from "@/features/dashboard/metric-card";
import { DataTable } from "@/components/data-table/data-table";
import { EmptyState } from "@/components/feedback/empty-state";
import { AlertMessage } from "@/components/feedback/alert-message";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { StatusBadge } from "@/components/ui/status-badge";
import { Button } from "@/components/ui/button";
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
import { formatDate, formatDateTime, shortId } from "@/lib/format";
import { useStudentDetail } from "@/features/participants/queries";
import {
  useExamOptions,
  useExamSession,
} from "@/features/exam-sessions/queries";
import { useExam } from "@/features/exams/queries";
import { useParticipantMap } from "@/features/monitoring/use-participant-map";
import { useMonitoringSocket } from "@/hooks/use-monitoring-socket";
import { EventDetailDialog } from "@/features/monitoring/event-detail-dialog";
import { computeSessionRisk } from "@/features/monitoring/incidents";
import {
  EVENT_TYPES,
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
  SupervisorReview,
} from "@/types";

export function EventReview({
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
  const [detailEvent, setDetailEvent] = useState<MonitoringEvent | null>(null);

  const examSessionOptions = useMonitoringExamSessionOptions();
  const examOptions = useExamOptions();
  const sessionOptions = useMonitoringSessionOptions(examSessionId);
  const selectedSessionQuery = useMonitoringSession(monitoringSessionId);
  const eventsQuery = useMonitoringEvents(monitoringSessionId, {
    page,
    eventType,
  });
  const reviewsQuery = useMonitoringReviews(monitoringSessionId);
  const participantMap = useParticipantMap(examSessionId);
  const examSessionQuery = useExamSession(examSessionId);

  const session = selectedSessionQuery.data;
  const participant = session
    ? participantMap.participantsById.get(session.participant_id)
    : undefined;
  const student = useStudentDetail(participant?.student_id);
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
        student.data?.full_name ??
        participantMap.studentNames.get(participant.student_id) ??
        `Student ${shortId(participant.student_id)}`
      );
    }
    if (session) return `Participant ${shortId(session.participant_id)}`;
    return "Not available";
  }, [participant, participantMap.studentNames, session, student.data]);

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
          <span className="inline-flex rounded-md border border-border bg-background px-2 py-0.5 text-xs font-medium text-secondary">
            {eventTypeLabel(row.original.event_type)}
          </span>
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
            return <span className="text-sm text-secondary">Not reviewed</span>;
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
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setDetailEvent(row.original)}
          >
            View
          </Button>
        ),
      },
    ],
    [
      monitoringSessionId,
      participantLabel,
      reviewsByEvent,
    ]
  );

  useMonitoringSocket(
    monitoringSessionId
      ? [`monitoring:${monitoringSessionId}`]
      : examSessionId
        ? [`exam-session:${examSessionId}`]
        : [],
    () => {
      void queryClient.invalidateQueries({
        queryKey: monitoringQueryKeys.all,
      });
    }
  );

  const total = eventsQuery.data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / EVENTS_PAGE_SIZE));
  const allReviews = reviewsQuery.data?.items ?? [];

  const refresh = () => {
    void queryClient.invalidateQueries({
      queryKey: monitoringQueryKeys.all,
    });
  };

  const optionsTotal = examSessionOptions.data?.total ?? 0;
  const optionsShown = examSessionOptions.data?.items.length ?? 0;
  const selectedMonitoringOption = sessionOptions.data?.items.find(
    (item) => item.id === monitoringSessionId
  );

  const eventEmptyDescription = eventType
    ? "No events match the selected event type for this monitoring session."
    : "The backend returned zero events for this monitoring session.";

  const detailHref = examSessionId
    ? `/admin/monitoring/${monitoringSessionId}?exam_session_id=${examSessionId}`
    : `/admin/monitoring/${monitoringSessionId}`;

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

      <AlertMessage title="Read-only review. Events are automated observations, not proof of misconduct.">
        Administrators have read-only access. Supervisors record decisions
        separately. Updates arrive in real time; use Refresh to reload
        manually.
      </AlertMessage>

      <Card>
        <div className="flex items-start gap-4 p-5">
          <span
            aria-hidden="true"
            className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary"
          >
            <ClipboardList className="h-5 w-5" />
          </span>
          <div className="min-w-0">
            <CardTitle>Select a monitoring session</CardTitle>
            <CardDescription>
              The backend lists events per monitoring session, not globally.
              Choose an exam session, then a monitoring session.
            </CardDescription>
          </div>
        </div>
        <CardContent className="space-y-4 border-t border-border/80">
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
              icon={ClipboardList}
              title="Select a monitoring session"
              description={
                examSessionId
                  ? "Choose a monitoring session to load its persisted events."
                  : "Select an exam session first, then choose a monitoring session to review its persisted events."
              }
            />
          ) : (
            <div className="space-y-2.5 rounded-lg border border-border bg-accent/40 px-4 py-3.5">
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
                    {eventsQuery.data && eventsQuery.data.items.length > 0 && (() => {
                      const risk = computeSessionRisk(eventsQuery.data.items);
                      return (
                        <StatusBadge tone={risk.tone}>
                          {risk.label} ({risk.score}/100 · {risk.incidentCount} incidents)
                        </StatusBadge>
                      );
                    })()}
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
                        href={`/admin/monitoring/${session.id}?exam_session_id=${examSessionId ?? ""}`}
                      >
                        Open monitoring session
                      </Link>
                    </Button>
                    {participant && (
                      <Button asChild variant="secondary" size="sm">
                        <Link href={`/admin/users/${participant.student_id}`}>
                          View student account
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
          <section
            aria-label="Monitoring summary"
            className="grid gap-4 sm:grid-cols-3"
          >
            <MetricCard
              label="Persisted events"
              value={eventsQuery.isError ? null : total}
              loading={eventsQuery.isLoading}
              error={eventsQuery.isError}
              icon={ClipboardList}
              hint="Automated observations for this session"
            />
            <MetricCard
              label="Supervisor reviews"
              value={allReviews.length}
              loading={reviewsQuery.isLoading}
              error={reviewsQuery.isError}
              icon={MessageSquareText}
              hint="Human decisions recorded"
            />
            <MetricCard
              label="Monitoring status"
              value={
                session
                  ? monitoringStatusLabel(session.status)
                  : selectedSessionQuery.isError
                    ? null
                    : "—"
              }
              loading={selectedSessionQuery.isLoading}
              error={selectedSessionQuery.isError}
              icon={Activity}
              hint={
                session
                  ? `Worker: ${session.worker_available ? "available" : "unavailable"}`
                  : "Saved lifecycle state"
              }
            />
          </section>

          <Card>
            <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
              <div className="flex items-start gap-4">
                <span
                  aria-hidden="true"
                  className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary"
                >
                  <ClipboardList className="h-5 w-5" />
                </span>
                <div>
                  <CardTitle>Persisted events</CardTitle>
                  <CardDescription>
                    Automated observations in backend order (oldest first).
                    Select an event to review its details.
                  </CardDescription>
                </div>
              </div>
              <div className="w-full sm:w-56">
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
                total={eventsQuery.data ? total : undefined}
                itemLabel="events"
                onPageChange={setPage}
              />
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="flex items-start gap-4">
              <span
                aria-hidden="true"
                className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary"
              >
                <MessageSquareText className="h-5 w-5" />
              </span>
              <div>
                <CardTitle>Supervisor reviews (human decisions)</CardTitle>
                <CardDescription>
                  Append-only human review records for this monitoring session.
                  Read-only for administrators.
                </CardDescription>
              </div>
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
                Administrator accounts cannot create or change reviews. The
                backend review endpoint is restricted to supervisors.
              </p>
            </CardContent>
          </Card>
        </>
      )}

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
