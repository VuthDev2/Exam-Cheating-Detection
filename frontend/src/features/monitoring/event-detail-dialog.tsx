"use client";

import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { formatDateTime, shortId } from "@/lib/format";
import {
  eventTypeLabel,
  reviewDecisionBadgeVariant,
  reviewDecisionLabel,
} from "@/features/monitoring/constants";
import type { MonitoringEvent, SupervisorReview } from "@/types";

export function EventDetailDialog({
  event,
  monitoringSessionId,
  participantLabel,
  examSessionLabel,
  monitoringDetailHref,
  reviews,
  onOpenChange,
}: {
  event: MonitoringEvent | null;
  monitoringSessionId: string;
  participantLabel: string;
  examSessionLabel: string;
  monitoringDetailHref: string;
  reviews: SupervisorReview[];
  onOpenChange: (open: boolean) => void;
}) {
  const eventReviews = event
    ? reviews.filter((review) => review.monitoring_event_id === event.id)
    : [];

  return (
    <Dialog
      open={event !== null}
      onOpenChange={(open) => {
        if (!open) onOpenChange(false);
      }}
    >
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-y-auto">
        {event && (
          <>
            <DialogHeader>
              <DialogTitle>Event observation</DialogTitle>
              <DialogDescription>
                Automated observation saved by the monitoring engine. This
                view is read-only.
              </DialogDescription>
            </DialogHeader>

            <div
              role="note"
              className="rounded-md border border-border bg-surface px-3 py-2 text-sm text-secondary"
            >
              <p className="font-medium text-foreground">
                Automated detection, not a human decision.
              </p>
              <p className="mt-1">
                This event is an observation. It is not proof of misconduct and
                does not label the student as cheating.
              </p>
            </div>

            <dl className="grid gap-x-6 gap-y-4 sm:grid-cols-2">
              <div>
                <dt className="text-sm text-secondary">Event type</dt>
                <dd className="mt-1">
                  <Badge variant="default">
                    {eventTypeLabel(event.event_type)}
                  </Badge>
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Occurred at</dt>
                <dd className="mt-1 text-sm text-foreground">
                  {formatDateTime(event.occurred_at)}
                </dd>
              </div>
              <div className="sm:col-span-2">
                <dt className="text-sm text-secondary">Observation</dt>
                <dd className="mt-1 text-sm text-foreground">
                  {event.description}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Confidence</dt>
                <dd className="mt-1 text-sm text-foreground">
                  {event.confidence === null
                    ? "Not provided"
                    : event.confidence}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Face count</dt>
                <dd className="mt-1 text-sm text-foreground">
                  {event.face_count === null
                    ? "Not available"
                    : event.face_count}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Monitoring session</dt>
                <dd className="mt-1 text-sm text-foreground">
                  {shortId(monitoringSessionId)}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Participant</dt>
                <dd className="mt-1 text-sm text-foreground">
                  {participantLabel}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Exam session</dt>
                <dd className="mt-1 text-sm text-foreground">
                  {examSessionLabel || "Context not provided"}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Event ID</dt>
                <dd className="mt-1 break-all font-mono text-xs text-foreground">
                  {event.id}
                </dd>
              </div>
            </dl>

            <section
              aria-label="Supervisor reviews for this event"
              className="space-y-3 border-t border-border pt-4"
            >
              <div>
                <h3 className="text-sm font-semibold text-foreground">
                  Human review records for this event
                </h3>
                <p className="mt-1 text-xs text-secondary">
                  Supervisor reviews are separate manual decisions. They are
                  not created by the monitoring engine.
                </p>
              </div>
              {eventReviews.length === 0 ? (
                <p className="text-sm text-secondary">
                  No supervisor review is recorded for this event.
                </p>
              ) : (
                <div className="space-y-3">
                  {eventReviews.map((review) => (
                    <div
                      key={review.id}
                      className="rounded-md border border-border px-3 py-2"
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge
                          variant={reviewDecisionBadgeVariant(review.decision)}
                        >
                          {reviewDecisionLabel(review.decision)}
                        </Badge>
                        <span className="text-xs text-secondary">
                          {formatDateTime(review.created_at)}
                        </span>
                      </div>
                      <p className="mt-2 text-sm text-foreground">
                        {review.notes || "No notes provided."}
                      </p>
                      <p className="mt-1 break-all font-mono text-xs text-secondary">
                        Reviewer ID: {review.reviewer_id}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <DialogFooter>
              <Button asChild variant="secondary" size="sm">
                <Link href={monitoringDetailHref}>
                  Open monitoring session
                </Link>
              </Button>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => onOpenChange(false)}
              >
                Close
              </Button>
            </DialogFooter>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
