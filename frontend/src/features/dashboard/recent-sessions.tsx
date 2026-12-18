"use client";

import Link from "next/link";
import type { ColumnDef } from "@tanstack/react-table";
import { DataTable } from "@/components/data-table/data-table";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { getDashboardErrorMessage } from "@/features/dashboard/errors";
import { formatDateTime, shortId } from "@/features/dashboard/format";
import { useExamSessionsOverview } from "@/features/dashboard/queries";
import { examSessionStatusLabel } from "@/features/exam-sessions/constants";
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
      <Link
        href={`/admin/exam-sessions/${row.original.id}`}
        className="font-mono text-xs font-medium text-primary underline-offset-4 hover:underline"
      >
        {shortId(row.original.id)}
      </Link>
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
        {examSessionStatusLabel(row.original.status)}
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
      <CardHeader className="flex items-center justify-between gap-3">
        <div>
          <CardTitle>Exam sessions</CardTitle>
          <CardDescription>
            Scheduled exam sessions, ordered by scheduled start time.
          </CardDescription>
        </div>
        <Button asChild variant="secondary" size="sm">
          <Link href="/admin/exam-sessions">View all</Link>
        </Button>
      </CardHeader>
      <CardContent className="px-0 pb-0 pt-0">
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
