"use client";

import Link from "next/link";
import type { ColumnDef } from "@tanstack/react-table";
import { DataTable } from "@/components/data-table/data-table";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { getDashboardErrorMessage } from "@/features/dashboard/errors";
import { formatDate, formatDateTime } from "@/features/dashboard/format";
import { useRecentExams } from "@/features/dashboard/queries";
import { examStatusLabel } from "@/features/exams/constants";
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
      <Link
        href={`/admin/exams/${row.original.id}`}
        className="font-medium text-foreground underline-offset-4 hover:text-primary hover:underline"
      >
        {row.original.title}
      </Link>
    ),
  },
  {
    accessorKey: "status",
    header: "Status",
    cell: ({ row }) => (
      <Badge variant={statusVariants[row.original.status] ?? "default"}>
        {examStatusLabel(row.original.status)}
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
      <CardHeader className="flex items-center justify-between gap-3">
        <div>
          <CardTitle>Recently created exams</CardTitle>
          <CardDescription>
            The newest exams, ordered by creation record.
          </CardDescription>
        </div>
        <Button asChild variant="secondary" size="sm">
          <Link href="/admin/exams">View all</Link>
        </Button>
      </CardHeader>
      <CardContent className="px-0 pb-0 pt-0">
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
