"use client";

import { useState } from "react";
import Link from "next/link";
import type { ColumnDef } from "@tanstack/react-table";
import { Plus, X } from "lucide-react";
import { DataTable } from "@/components/data-table/data-table";
import {
  FilterGroup,
  TableToolbar,
} from "@/components/data-table/table-toolbar";
import { StatusBadge } from "@/components/ui/status-badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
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
    header: "Exam",
    cell: ({ row }) => (
      <Link
        href={`/admin/exams/${row.original.id}`}
        className="block min-w-[180px] max-w-[340px] break-words font-medium text-foreground underline-offset-4 hover:text-primary hover:underline"
      >
        {row.original.title}
      </Link>
    ),
  },
  {
    accessorKey: "status",
    header: "Status",
    cell: ({ row }) => (
      <StatusBadge
        tone={EXAM_STATUS_BADGE_VARIANT[row.original.status] ?? "neutral"}
      >
        {examStatusLabel(row.original.status)}
      </StatusBadge>
    ),
  },
  {
    accessorKey: "duration_minutes",
    header: "Duration",
    meta: { className: "hidden lg:table-cell whitespace-nowrap" },
    cell: ({ row }) => `${row.original.duration_minutes} min`,
  },
  {
    accessorKey: "scheduled_start",
    header: "Scheduled start",
    meta: { className: "hidden xl:table-cell" },
    cell: ({ row }) => (
      <span className="whitespace-nowrap text-secondary">
        {formatDateTime(row.original.scheduled_start)}
      </span>
    ),
  },
  {
    accessorKey: "created_at",
    header: "Created",
    meta: { className: "hidden 2xl:table-cell" },
    cell: ({ row }) => (
      <span className="whitespace-nowrap text-secondary">
        {formatDateTime(row.original.created_at)}
      </span>
    ),
  },
  {
    id: "actions",
    header: "",
    meta: { className: "whitespace-nowrap text-right" },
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
          <Button onClick={() => setCreateOpen(true)}>
            <Plus className="mr-2 h-4 w-4" aria-hidden="true" />
            Create exam
          </Button>
        }
      />

      <Card>
        <div className="px-5 pt-5">
          <TableToolbar
            actions={
              statusFilter ? (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setStatusFilter(undefined);
                    setPage(1);
                  }}
                  className="text-secondary"
                >
                  <X className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                  Clear filters
                </Button>
              ) : undefined
            }
          >
            <FilterGroup label="Exam status">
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
            </FilterGroup>
          </TableToolbar>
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
          total={query.data ? total : undefined}
          itemLabel="exams"
          onPageChange={setPage}
        />
      </Card>

      <ExamFormDialog open={createOpen} onOpenChange={setCreateOpen} />
    </div>
  );
}
