"use client";

import Link from "next/link";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { StatusBadge } from "@/components/ui/status-badge";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { LoadingState } from "@/components/feedback/loading-state";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime, shortId } from "@/lib/format";
import {
  calibrationStatusBadgeVariant,
  calibrationStatusLabel,
  monitoringStatusBadgeVariant,
  monitoringStatusLabel,
} from "@/features/monitoring/constants";
import { useMonitoringSessions } from "@/features/monitoring/queries";

interface SessionMonitoringRecordsProps {
  examSessionId: string;
  basePath: "/admin" | "/supervisor";
  /** Supervisors get a direct link into the human review screen. */
  reviewBasePath?: string;
}

export function SessionMonitoringRecords({
  examSessionId,
  basePath,
  reviewBasePath,
}: SessionMonitoringRecordsProps) {
  const query = useMonitoringSessions(examSessionId, 1);
  const items = query.data?.items ?? [];
  const total = query.data?.total ?? items.length;
  const monitoringListHref = `${basePath}/monitoring?exam_session_id=${examSessionId}`;

  return (
    <Card>
      <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <CardTitle>Monitoring records</CardTitle>
          <CardDescription>
            Monitoring sessions recorded for this exam session.
          </CardDescription>
        </div>
        <Button asChild variant="secondary" size="sm">
          <Link href={monitoringListHref}>Open monitoring</Link>
        </Button>
      </CardHeader>
      <CardContent className="px-0 pb-0 pt-0">
        {query.isLoading ? (
          <LoadingState label="Loading monitoring records…" />
        ) : query.isError ? (
          <ErrorState
            message={getApiErrorMessage(query.error)}
            onRetry={() => void query.refetch()}
          />
        ) : items.length === 0 ? (
          <EmptyState
            title="No monitoring sessions"
            description="No monitoring session has been created for this exam session yet."
          />
        ) : (
          <>
            <ul className="divide-y divide-border">
              {items.map((item) => (
                <li
                  key={item.id}
                  className="flex flex-col gap-3 px-5 py-4 transition-colors duration-fast hover:bg-accent/50 lg:flex-row lg:items-center lg:justify-between"
                >
                  <div className="min-w-0 space-y-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Link
                        href={`${basePath}/monitoring/${item.id}?exam_session_id=${examSessionId}`}
                        className="font-mono text-xs font-medium text-primary underline-offset-4 hover:underline"
                      >
                        {shortId(item.id)}
                      </Link>
                      <StatusBadge
                        tone={monitoringStatusBadgeVariant(item.status)}
                      >
                        {monitoringStatusLabel(item.status)}
                      </StatusBadge>
                      <StatusBadge
                        tone={calibrationStatusBadgeVariant(
                          item.calibration_status
                        )}
                      >
                        Calibration:{" "}
                        {calibrationStatusLabel(item.calibration_status)}
                      </StatusBadge>
                    </div>
                    <dl className="flex flex-wrap gap-x-5 gap-y-1.5 text-xs">
                      <div>
                        <dt className="inline text-secondary">Lifecycle: </dt>
                        <dd className="inline font-medium text-foreground">
                          {monitoringStatusLabel(item.status)}
                        </dd>
                      </div>
                      <div>
                        <dt className="inline text-secondary">Worker: </dt>
                        <dd className="inline font-medium text-foreground">
                          {item.worker_available ? "Available" : "Unavailable"}
                          {" · "}
                          <span className="font-mono text-[11px]">
                            {item.worker_state || "unknown"}
                          </span>
                        </dd>
                      </div>
                      <div>
                        <dt className="inline text-secondary">Started: </dt>
                        <dd className="inline text-foreground">
                          {item.started_at
                            ? formatDateTime(item.started_at)
                            : "Not started"}
                        </dd>
                      </div>
                    </dl>
                  </div>
                  <div className="flex shrink-0 flex-wrap gap-2">
                    <Button asChild variant="secondary" size="sm">
                      <Link
                        href={`${basePath}/monitoring/${item.id}?exam_session_id=${examSessionId}`}
                      >
                        View
                      </Link>
                    </Button>
                    {reviewBasePath && (
                      <Button asChild variant="secondary" size="sm">
                        <Link
                          href={`${reviewBasePath}?exam_session_id=${examSessionId}&monitoring_session_id=${item.id}`}
                        >
                          Review events
                        </Link>
                      </Button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
            {total > items.length && (
              <div className="flex flex-col gap-2 border-t border-border px-5 py-3 text-xs text-secondary sm:flex-row sm:items-center sm:justify-between">
                <p>
                  Showing the first {items.length} of {total} monitoring
                  sessions.
                </p>
                <Link
                  href={monitoringListHref}
                  className="font-medium text-primary underline-offset-4 hover:underline"
                >
                  View all monitoring sessions
                </Link>
              </div>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}
