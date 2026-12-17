"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { DataTable } from "@/components/data-table/data-table";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { getDashboardErrorMessage } from "@/features/dashboard/errors";
import { formatDate, formatDateTime } from "@/features/dashboard/format";
import { useRecentExams } from "@/features/dashboard/queries";
import type { Exam, ExamStatus } from "@/types";

const statusVariants: Record<ExamStatus, BadgeProps["variant"]> = {
  published: "success",
  draft: "warning",
  archived: "default",
};

const columns: ColumnDef<Exam>[] = [
  {
    accessorKey: "title",
    header: "Title",
    cell: ({ row }) => (
      <span className="font-medium text-foreground">
        {row.original.title}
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
    accessorKey: "duration_minutes",
    header: "Duration",
    cell: ({ row }) => `${row.original.duration_minutes} min`,
  },
  {
    accessorKey: "scheduled_start",
    header: "Scheduled start",
    cell: ({ row }) => formatDateTime(row.original.scheduled_start),
  },
  {
    accessorKey: "created_at",
    header: "Created",
    cell: ({ row }) => formatDate(row.original.created_at),
  },
];

export function RecentExams() {
  const query = useRecentExams();

  return (
    <Card>
      <CardHeader>
        <CardTitle>Recently created exams</CardTitle>
        <CardDescription>
          The newest exams, ordered by creation record.
        </CardDescription>
      </CardHeader>
      <CardContent className="px-0 pb-0">
        <DataTable
          columns={columns}
          data={query.data?.items ?? []}
          loading={query.isLoading}
          error={query.isError ? getDashboardErrorMessage(query.error) : null}
          onRetry={() => void query.refetch()}
          emptyTitle="No exams yet"
          emptyDescription="Exams will appear here after they are created."
        />
      </CardContent>
    </Card>
  );
}
