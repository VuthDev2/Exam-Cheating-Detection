"use client";

import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { monitoringApi, examSessionsApi } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime, shortId } from "@/lib/format";
import { StatusBadge } from "@/components/ui/status-badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { DataTable } from "@/components/data-table/data-table";
import { AlertMessage } from "@/components/feedback/alert-message";
import {
  reviewDecisionBadgeVariant,
  reviewDecisionLabel,
} from "@/features/monitoring/constants";
import type { SupervisorReview } from "@/types";

const PAGE_SIZE = 10;

const columns: ColumnDef<SupervisorReview>[] = [
  {
    accessorKey: "decision",
    header: "Decision",
    cell: ({ row }) => (
      <StatusBadge
        tone={reviewDecisionBadgeVariant(row.original.decision)}
      >
        {reviewDecisionLabel(row.original.decision)}
      </StatusBadge>
    ),
  },
  {
    accessorKey: "notes",
    header: "Notes",
    cell: ({ row }) => (
      <span className="block max-w-[160px] break-words text-sm text-foreground sm:max-w-[240px] lg:max-w-xs xl:max-w-sm">
        {row.original.notes || (
          <span className="text-secondary">No notes provided.</span>
        )}
      </span>
    ),
  },
  {
    id: "event",
    header: "Event reference",
    meta: { className: "hidden lg:table-cell" },
    cell: ({ row }) => (
      <div>
        <p className="font-mono text-xs text-foreground">
          {row.original.monitoring_event_id
            ? shortId(row.original.monitoring_event_id)
            : "Session-level review"}
        </p>
        <p className="mt-0.5 font-mono text-[11px] text-secondary">
          Monitoring {shortId(row.original.monitoring_session_id)}
        </p>
      </div>
    ),
  },
  {
    accessorKey: "created_at",
    header: "Reviewed at",
    meta: { className: "hidden xl:table-cell" },
    cell: ({ row }) => (
      <span className="whitespace-nowrap text-secondary">
        {formatDateTime(row.original.created_at)}
      </span>
    ),
  },
  {
    accessorKey: "reviewer_id",
    header: "Reviewer ID",
    meta: { className: "hidden 2xl:table-cell" },
    cell: ({ row }) => (
      <span className="break-all font-mono text-xs text-secondary">
        {row.original.reviewer_id}
      </span>
    ),
  },
];

export function SupervisorHistory() {
  const [decisionFilter, setDecisionFilter] = useState<string>("all");
  const [page, setPage] = useState(1);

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

  const pageCount = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, pageCount);
  const visible = filtered.slice(
    (safePage - 1) * PAGE_SIZE,
    safePage * PAGE_SIZE
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="Review history"
        description="Human review decisions recorded for monitoring observations."
      />

      <AlertMessage title="Scope of this history">
        This view collects reviews from up to 100 exam sessions returned for
        your account, including up to 100 monitoring sessions per exam session.
        It may not include every review in the organization. Results are
        filtered and paged in this browser after they load.
      </AlertMessage>

      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <CardTitle>Submitted reviews</CardTitle>
            <p className="mt-1 text-sm text-secondary">
              {query.isSuccess
                ? `${filtered.length} review${filtered.length === 1 ? "" : "s"} loaded`
                : "Loading review records"}
            </p>
          </div>
          <div className="w-full sm:w-52">
            <span className="mb-1.5 block text-xs font-medium text-secondary">
              Decision
            </span>
            <Select
              value={decisionFilter}
              onValueChange={(value) => {
                setDecisionFilter(value);
                setPage(1);
              }}
            >
              <SelectTrigger aria-label="Filter by decision">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All decisions</SelectItem>
                <SelectItem value="no_issue">No issue</SelectItem>
                <SelectItem value="needs_attention">Needs attention</SelectItem>
                <SelectItem value="inconclusive">Inconclusive</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </CardHeader>
        <CardContent className="px-0 pb-0 pt-0">
          <DataTable
            columns={columns}
            data={visible}
            loading={query.isLoading}
            error={query.isError ? getApiErrorMessage(query.error) : null}
            onRetry={() => void query.refetch()}
            emptyTitle="No reviews recorded"
            emptyDescription={
              decisionFilter === "all"
                ? "No supervisor reviews have been submitted for your assigned sessions."
                : "No loaded reviews match the selected decision."
            }
            page={safePage}
            pageCount={pageCount}
            onPageChange={setPage}
          />
        </CardContent>
      </Card>
    </div>
  );
}

export { SupervisorHistory as SupervisorReviews };
export { SupervisorHistory as History };
export { SupervisorHistory as ReviewHistory };
