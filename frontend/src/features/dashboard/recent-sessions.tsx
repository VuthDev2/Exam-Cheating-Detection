"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { DataTable } from "@/components/data-table/data-table";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { getDashboardErrorMessage } from "@/features/dashboard/errors";
import { formatDateTime, shortId } from "@/features/dashboard/format";
import { useExamSessionsOverview } from "@/features/dashboard/queries";
import type { ExamSession, ExamSessionStatus } from "@/types";

const statusVariants: Record<ExamSessionStatus, BadgeProps["variant"]> = {
  scheduled: "primary",
  running: "warning",
  finished: "success",
  cancelled: "danger",
};

const columns: ColumnDef<ExamSession>[] = [
  {
    accessorKey: "id",
    header: "Session",
    cell: ({ row }) => (
      <span className="font-mono text-xs text-foreground">
        {shortId(row.original.id)}
      </span>
    ),
  },
  {
    accessorKey: "exam_id",
    header: "Exam",
    cell: ({ row }) => (
      <span className="font-mono text-xs text-secondary">
        {shortId(row.original.exam_id)}
      </span>
    ),
  },
  {
    accessorKey: "status",
    header: "Status",
    cell: ({ row }) => (
      <Badge variant={statusVariants[row.original.status] ?? "default"}>
        {row.original.status}
      </Badge>
    ),
  },
  {
    accessorKey: "scheduled_start",
    header: "Scheduled start",
    cell: ({ row }) => formatDateTime(row.original.scheduled_start),
  },
  {
    accessorKey: "scheduled_end",
    header: "Scheduled end",
    cell: ({ row }) => formatDateTime(row.original.scheduled_end),
  },
];

export function RecentSessions() {
  const query = useExamSessionsOverview();

  return (
    <Card>
      <CardHeader>
        <CardTitle>Exam sessions</CardTitle>
        <CardDescription>
          Scheduled exam sessions, ordered by scheduled start time.
        </CardDescription>
      </CardHeader>
      <CardContent className="px-0 pb-0">
        <DataTable
          columns={columns}
          data={query.data?.items ?? []}
          loading={query.isLoading}
          error={query.isError ? getDashboardErrorMessage(query.error) : null}
          onRetry={() => void query.refetch()}
          emptyTitle="No exam sessions yet"
          emptyDescription="Exam sessions will appear here after they are created."
        />
      </CardContent>
    </Card>
  );
}
