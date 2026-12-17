"use client";

import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { monitoringApi, examSessionsApi } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime, shortId } from "@/lib/format";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState } from "@/components/feedback/empty-state";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import {
  reviewDecisionBadgeVariant,
  reviewDecisionLabel,
} from "@/features/monitoring/constants";
import type { SupervisorReview } from "@/types";

export function SupervisorHistory() {
  const [decisionFilter, setDecisionFilter] = useState<string>("all");

  const query = useQuery({
    queryKey: ["supervisor", "history", "reviews"],
    queryFn: async () => {
      const sessionsResponse = await examSessionsApi.list({
        limit: 100,
        offset: 0,
      });
      const reviews: SupervisorReview[] = [];
      for (const examSession of sessionsResponse.items) {
        const monitoringResponse =
          await monitoringApi.listForExamSession(examSession.id, {
            limit: 100,
            offset: 0,
          });
        for (const monitoringSession of monitoringResponse.items) {
          const reviewResponse = await monitoringApi.listReviews(
            monitoringSession.id,
            { limit: 100, offset: 0 }
          );
          reviews.push(...reviewResponse.items);
        }
      }
      return reviews;
    },
  });

  const reviews = useMemo(() => query.data ?? [], [query.data]);
  const filtered = useMemo(() => {
    if (decisionFilter === "all") return reviews;
    return reviews.filter((review) => review.decision === decisionFilter);
  }, [reviews, decisionFilter]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Review history"
        description="Submitted supervisor review decisions."
      />

      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <CardTitle>Submitted reviews</CardTitle>
          <div className="w-full sm:w-48">
            <select
              aria-label="Filter by decision"
              className="w-full rounded-md border border-border bg-surface px-3 py-2 text-sm"
              value={decisionFilter}
              onChange={(event) => setDecisionFilter(event.target.value)}
            >
              <option value="all">All decisions</option>
              <option value="no_issue">No issue</option>
              <option value="needs_attention">Needs attention</option>
              <option value="inconclusive">Inconclusive</option>
            </select>
          </div>
        </CardHeader>
        <CardContent>
          {query.isLoading ? (
            <LoadingState label="Loading review history…" />
          ) : query.isError ? (
            <ErrorState
              message={getApiErrorMessage(query.error)}
              onRetry={() => void query.refetch()}
            />
          ) : filtered.length === 0 ? (
            <EmptyState
              title="No reviews recorded"
              description="No supervisor reviews have been submitted for your assigned sessions."
            />
          ) : (
            <div className="divide-y divide-border">
              {filtered.map((review) => (
                <div
                  key={review.id}
                  className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-start sm:justify-between"
                >
                  <div className="space-y-1">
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
                    <p className="text-sm text-foreground">
                      {review.notes || "No notes provided."}
                    </p>
                    <p className="text-xs text-secondary">
                      Event:{" "}
                      {review.monitoring_event_id
                        ? shortId(review.monitoring_event_id)
                        : "Session-level review"}
                    </p>
                  </div>
                  <div className="space-y-1 text-xs text-secondary">
                    <p>Monitoring session: {shortId(review.monitoring_session_id)}</p>
                    <p>Reviewer ID: {review.reviewer_id}</p>
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export { SupervisorHistory as SupervisorReviews };
export { SupervisorHistory as History };
export { SupervisorHistory as ReviewHistory };
