"use client";

import { useState } from "react";
import Link from "next/link";
import type { ColumnDef } from "@tanstack/react-table";
import { Plus } from "lucide-react";
import { DataTable } from "@/components/data-table/data-table";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime } from "@/lib/format";
import {
  EXAM_STATUSES,
  EXAM_STATUS_BADGE_VARIANT,
  examStatusLabel,
} from "@/features/exams/constants";
import { EXAMS_PAGE_SIZE, useExamsList } from "@/features/exams/queries";
import { ExamFormDialog } from "@/features/exams/exam-form-dialog";
import type { Exam, ExamStatus } from "@/types";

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
      <Badge
        variant={
          EXAM_STATUS_BADGE_VARIANT[row.original.status] ?? "default"
        }
      >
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
    cell: ({ row }) => formatDateTime(row.original.created_at),
  },
  {
    id: "actions",
    header: "",
    cell: ({ row }) => (
      <Button asChild variant="secondary" size="sm">
        <Link href={`/admin/exams/${row.original.id}`}>View</Link>
      </Button>
    ),
  },
];

export function ExamsManagement() {
  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState<ExamStatus | undefined>();
  const [createOpen, setCreateOpen] = useState(false);

  const query = useExamsList({ page, status: statusFilter });
  const total = query.data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / EXAMS_PAGE_SIZE));

  return (
    <div className="space-y-6">
      <PageHeader
        title="Exams"
        description="Create, review, and manage examination records."
        actions={
          <Button size="sm" onClick={() => setCreateOpen(true)}>
            <Plus className="mr-2 h-4 w-4" />
            Create exam
          </Button>
        }
      />

      <Card>
        <CardContent className="space-y-4">
          <div className="w-full sm:w-48">
            <Select
              value={statusFilter ?? "all"}
              onValueChange={(value) => {
                setStatusFilter(
                  value === "all" ? undefined : (value as ExamStatus)
                );
                setPage(1);
              }}
            >
              <SelectTrigger aria-label="Filter by status">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All statuses</SelectItem>
                {EXAM_STATUSES.map((status) => (
                  <SelectItem key={status} value={status}>
                    {examStatusLabel(status)}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <DataTable
            columns={columns}
            data={query.data?.items ?? []}
            loading={query.isLoading}
            error={query.isError ? getApiErrorMessage(query.error) : null}
            onRetry={() => void query.refetch()}
            emptyTitle="No exams found"
            emptyDescription={
              statusFilter
                ? "No exams match the selected status."
                : "Create an exam to get started."
            }
            page={page}
            pageCount={pageCount}
            onPageChange={setPage}
          />
        </CardContent>
      </Card>

      <ExamFormDialog open={createOpen} onOpenChange={setCreateOpen} />
    </div>
  );
}
