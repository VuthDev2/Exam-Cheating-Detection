"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import type { ColumnDef } from "@tanstack/react-table";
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
import { formatDateTime, shortId } from "@/lib/format";
import {
  EXAM_SESSION_STATUSES,
  EXAM_SESSION_STATUS_BADGE_VARIANT,
  examSessionStatusLabel,
} from "@/features/exam-sessions/constants";
import {
  EXAM_SESSIONS_PAGE_SIZE,
  useExamOptions,
  useExamSessionList,
} from "@/features/exam-sessions/queries";
import type { ExamSession, ExamSessionStatus } from "@/types";

export function SupervisorSessions() {
  const [page, setPage] = useState(1);
  const [examFilter, setExamFilter] = useState<string | undefined>();
  const [statusFilter, setStatusFilter] = useState<
    ExamSessionStatus | undefined
  >();

  const query = useExamSessionList({
    page,
    examId: examFilter,
    status: statusFilter,
  });
  const exams = useExamOptions();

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
          <span className="font-mono text-xs text-foreground">
            {shortId(row.original.id)}
          </span>
        ),
      },
      {
        accessorKey: "exam_id",
        header: "Exam",
        cell: ({ row }) => (
          <span className="text-foreground">
            {examTitles.get(row.original.exam_id) ??
              shortId(row.original.exam_id)}
          </span>
        ),
      },
      {
        accessorKey: "status",
        header: "Status",
        cell: ({ row }) => (
          <Badge
            variant={
              EXAM_SESSION_STATUS_BADGE_VARIANT[row.original.status] ??
              "default"
            }
          >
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
      {
        id: "actions",
        header: "",
        cell: ({ row }) => (
          <Button asChild variant="secondary" size="sm">
            <Link href={`/supervisor/exams/${row.original.id}`}>View</Link>
          </Button>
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
        title="Assigned exam sessions"
        description="Exam sessions you are authorized to supervise."
      />

      <Card>
        <CardContent className="space-y-4">
          <div className="flex flex-col gap-3 sm:flex-row">
            <div className="w-full sm:w-64">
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
            </div>

            <div className="w-full sm:w-48">
              <Select
                value={statusFilter ?? "all"}
                onValueChange={(value) => {
                  setStatusFilter(
                    value === "all"
                      ? undefined
                      : (value as ExamSessionStatus)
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
            </div>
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
                : "No exam sessions are assigned to you."
            }
            page={page}
            pageCount={pageCount}
            onPageChange={setPage}
          />
        </CardContent>
      </Card>
    </div>
  );
}

export { SupervisorSessions as SupervisorExamSessions };
export { SupervisorSessions as AssignedExamSessions };
export { SupervisorSessions as SupervisorSessionsManagement };
export { SupervisorSessions as AssignedSessions };
