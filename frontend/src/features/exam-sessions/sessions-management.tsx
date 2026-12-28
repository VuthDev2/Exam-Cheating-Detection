"use client";

import { useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import Link from "next/link";
import type { ColumnDef } from "@tanstack/react-table";
import { Copy, Plus, X } from "lucide-react";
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
import { examSessionsApi } from "@/lib/api";
import { formatDateTime, shortId } from "@/lib/format";
import {
  EXAM_SESSION_STATUSES,
  EXAM_SESSION_STATUS_BADGE_VARIANT,
  examSessionStatusLabel,
} from "@/features/exam-sessions/constants";
import {
  EXAM_SESSIONS_PAGE_SIZE,
  examSessionsQueryKeys,
  useExamOptions,
  useExamSessionList,
} from "@/features/exam-sessions/queries";
import { ExamSessionFormDialog } from "@/features/exam-sessions/exam-session-form-dialog";
import type { ExamSession, ExamSessionStatus } from "@/types";

export function SessionsManagement() {
  const queryClient = useQueryClient();
  const [page, setPage] = useState(1);
  const [examFilter, setExamFilter] = useState<string | undefined>();
  const [statusFilter, setStatusFilter] = useState<
    ExamSessionStatus | undefined
  >();
  const [createOpen, setCreateOpen] = useState(false);

  const query = useExamSessionList({
    page,
    examId: examFilter,
    status: statusFilter,
  });
  const exams = useExamOptions();

  const finishExpiredMutation = useMutation({
    mutationFn: () => examSessionsApi.finishExpired(),
    onSuccess: (data) => {
      toast.success(
        `Finished ${data.finished} expired session${
          data.finished === 1 ? "" : "s"
        }.`
      );
      void queryClient.invalidateQueries({
        queryKey: examSessionsQueryKeys.all,
      });
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error));
    },
  });

  const examTitles = useMemo(() => {
    const map = new Map<string, string>();
    for (const exam of exams.data ?? []) {
      map.set(exam.id, exam.title);
    }
    return map;
  }, [exams.data]);

  const columns = useMemo<ColumnDef<ExamSession>[]>(
    () => [
      {
        accessorKey: "id",
        header: "Session",
        cell: ({ row }) => (
          <div className="min-w-0">
            <Link
              href={`/admin/exam-sessions/${row.original.id}`}
              className="font-mono text-xs font-medium text-primary underline-offset-4 hover:underline"
            >
              {shortId(row.original.id)}
            </Link>
            <p className="mt-1 break-words text-sm text-foreground">
              {examTitles.get(row.original.exam_id) ??
                shortId(row.original.exam_id)}
            </p>
            <p className="mt-0.5 font-mono text-xs text-secondary">
              Exam {shortId(row.original.exam_id)}
            </p>
          </div>
        ),
      },
      {
        accessorKey: "status",
        header: "Status",
        cell: ({ row }) => (
          <StatusBadge
            tone={
              EXAM_SESSION_STATUS_BADGE_VARIANT[row.original.status] ??
              "neutral"
            }
          >
            {examSessionStatusLabel(row.original.status)}
          </StatusBadge>
        ),
      },
      {
        accessorKey: "scheduled_start",
        header: "Scheduled start",
        meta: { className: "hidden lg:table-cell" },
        cell: ({ row }) => (
          <span className="whitespace-nowrap text-secondary">
            {formatDateTime(row.original.scheduled_start)}
          </span>
        ),
      },
      {
        accessorKey: "scheduled_end",
        header: "Scheduled end",
        meta: { className: "hidden xl:table-cell" },
        cell: ({ row }) => (
          <span className="whitespace-nowrap text-secondary">
            {formatDateTime(row.original.scheduled_end)}
          </span>
        ),
      },
      {
        id: "actions",
        header: "",
        meta: { className: "whitespace-nowrap text-right" },
        cell: ({ row }) => (
          <div className="inline-flex items-center justify-end gap-1.5">
            {row.original.allow_link_join && (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => {
                  const link = `${window.location.origin}/student/exams/${row.original.id}`;
                  void navigator.clipboard?.writeText(link).then(
                    () => toast.success("Exam link copied to clipboard."),
                    () => toast.error("Could not copy exam link.")
                  );
                }}
              >
                <Copy className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                Copy link
              </Button>
            )}
            <Button asChild variant="secondary" size="sm">
              <Link href={`/admin/exam-sessions/${row.original.id}`}>View</Link>
            </Button>
          </div>
        ),
      },
    ],
    [examTitles]
  );

  const total = query.data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / EXAM_SESSIONS_PAGE_SIZE));
  const filtered = Boolean(examFilter || statusFilter);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Exam sessions"
        description="Schedule sessions, assign students, and manage the session lifecycle."
        actions={
          <div className="flex flex-wrap gap-2">
            <Button
              variant="secondary"
              onClick={() => finishExpiredMutation.mutate()}
              disabled={finishExpiredMutation.isPending}
            >
              {finishExpiredMutation.isPending
                ? "Finishing…"
                : "Finish expired"}
            </Button>
            <Button onClick={() => setCreateOpen(true)}>
              <Plus className="mr-2 h-4 w-4" aria-hidden="true" />
              Create session
            </Button>
          </div>
        }
      />

      <Card>
        <div className="px-5 pt-5">
          <TableToolbar
            actions={
              filtered ? (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setExamFilter(undefined);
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
            <FilterGroup label="Exam" className="sm:min-w-60">
              <Select
                value={examFilter ?? "all"}
                onValueChange={(value) => {
                  setExamFilter(value === "all" ? undefined : value);
                  setPage(1);
                }}
              >
                <SelectTrigger aria-label="Filter by exam">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All exams</SelectItem>
                  {(exams.data ?? []).map((exam) => (
                    <SelectItem key={exam.id} value={exam.id}>
                      {exam.title}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </FilterGroup>

            <FilterGroup label="Session status">
              <Select
                value={statusFilter ?? "all"}
                onValueChange={(value) => {
                  setStatusFilter(
                    value === "all" ? undefined : (value as ExamSessionStatus)
                  );
                  setPage(1);
                }}
              >
                <SelectTrigger aria-label="Filter by status">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All statuses</SelectItem>
                  {EXAM_SESSION_STATUSES.map((status) => (
                    <SelectItem key={status} value={status}>
                      {examSessionStatusLabel(status)}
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
          emptyTitle="No exam sessions found"
          emptyDescription={
            filtered
              ? "No exam sessions match the selected filters."
              : "Create an exam session to get started."
          }
          page={page}
          pageCount={pageCount}
          total={query.data ? total : undefined}
          itemLabel="sessions"
          onPageChange={setPage}
        />
      </Card>

      <ExamSessionFormDialog open={createOpen} onOpenChange={setCreateOpen} />
    </div>
  );
}
