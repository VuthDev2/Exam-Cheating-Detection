"use client";

import Link from "next/link";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { DetailItem, DetailList } from "@/components/ui/detail-list";
import { StatusBadge } from "@/components/ui/status-badge";
import { AlertMessage } from "@/components/feedback/alert-message";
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
      <DialogContent className="max-h-[calc(100dvh-2rem)] max-w-2xl overflow-y-auto">
        {event && (
          <>
            <DialogHeader>
              <DialogTitle>Event observation</DialogTitle>
              <DialogDescription>
                Automated observation saved by the monitoring engine. This
                view is read-only.
              </DialogDescription>
            </DialogHeader>

            <AlertMessage title="Automated detection, not a human decision.">
              This event is an observation. It is not proof of misconduct and
              does not label the student as cheating.
            </AlertMessage>

            <DetailList>
              <DetailItem label="Event type">
                <span className="inline-flex rounded-md border border-border bg-background px-2 py-0.5 text-xs font-medium text-secondary">
                  {eventTypeLabel(event.event_type)}
                </span>
              </DetailItem>
              <DetailItem label="Occurred at">
                {formatDateTime(event.occurred_at)}
              </DetailItem>
              <DetailItem label="Observation" wide>
                {event.description}
              </DetailItem>
              <DetailItem label="Confidence">
                {event.confidence === null
                  ? "Not provided"
                  : event.confidence}
              </DetailItem>
              <DetailItem label="Face count">
                {event.face_count === null
                  ? "Not available"
                  : event.face_count}
              </DetailItem>
              <DetailItem label="Monitoring session">
                {shortId(monitoringSessionId)}
              </DetailItem>
              <DetailItem label="Participant">
                {participantLabel}
              </DetailItem>
              <DetailItem label="Exam session">
                {examSessionLabel || "Context not provided"}
              </DetailItem>
              <DetailItem label="Event ID" mono>
                {event.id}
              </DetailItem>
            </DetailList>

            <section
              aria-label="Supervisor reviews for this event"
              className="space-y-3 border-t border-border pt-4"
            >
              <div>
                <h3 className="text-sm font-semibold text-foreground">
                  Human review records for this event
                </h3>
                <p className="mt-1 text-xs leading-5 text-secondary">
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
                      className="rounded-lg border border-border bg-background px-3.5 py-3"
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusBadge
                          tone={reviewDecisionBadgeVariant(review.decision)}
                        >
                          {reviewDecisionLabel(review.decision)}
                        </StatusBadge>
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
