"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import type { ColumnDef } from "@tanstack/react-table";
import { useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { DataTable } from "@/components/data-table/data-table";
import { FilterGroup } from "@/components/data-table/table-toolbar";
import { EmptyState } from "@/components/feedback/empty-state";
import { StatusBadge } from "@/components/ui/status-badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDate, formatDateTime, shortId } from "@/lib/format";
import { useParticipantMap } from "@/features/monitoring/use-participant-map";
import {
  calibrationStatusBadgeVariant,
  calibrationStatusLabel,
  monitoringStatusBadgeVariant,
  monitoringStatusLabel,
} from "@/features/monitoring/constants";
import {
  MONITORING_PAGE_SIZE,
  monitoringQueryKeys,
  useMonitoringExamSessionOptions,
  useMonitoringSessions,
} from "@/features/monitoring/queries";
import { useExamOptions } from "@/features/exam-sessions/queries";
import type { MonitoringSession } from "@/types";

export function MonitoringOverview({
  initialExamSessionId,
  basePath = "/admin",
}: {
  initialExamSessionId?: string;
  basePath?: string;
}) {
  const queryClient = useQueryClient();
  const [examSessionId, setExamSessionId] = useState<string | undefined>(
    initialExamSessionId
  );
  const [page, setPage] = useState(1);

  const examSessionOptions = useMonitoringExamSessionOptions();
  const examOptions = useExamOptions();
  const query = useMonitoringSessions(examSessionId, page);
  const participantMap = useParticipantMap(examSessionId);

  const examTitles = useMemo(() => {
    const map = new Map<string, string>();
    for (const exam of examOptions.data ?? []) {
      map.set(exam.id, exam.title);
    }
    return map;
  }, [examOptions.data]);

  const selectedExamSession = useMemo(
    () =>
      (examSessionOptions.data?.items ?? []).find(
        (session) => session.id === examSessionId
      ),
    [examSessionOptions.data, examSessionId]
  );

  const selectedExamSessionLabel = selectedExamSession
    ? `${examTitles.get(selectedExamSession.exam_id) ?? shortId(selectedExamSession.exam_id)} · ${shortId(selectedExamSession.id)}`
    : "";

  const columns = useMemo<ColumnDef<MonitoringSession>[]>(
    () => [
      {
        accessorKey: "id",
        header: "Monitoring session",
        cell: ({ row }) => (
          <Link
            href={`${basePath}/monitoring/${row.original.id}?exam_session_id=${examSessionId}`}
            className="font-mono text-xs text-primary underline-offset-4 hover:underline"
          >
            {shortId(row.original.id)}
          </Link>
        ),
      },
      {
        accessorKey: "participant_id",
        header: "Participant",
        cell: ({ row }) => {
          const participant = participantMap.participantsById.get(
            row.original.participant_id
          );
          if (!participant) {
            return (
              <span className="font-mono text-xs text-secondary">
                {shortId(row.original.participant_id)}
              </span>
            );
          }
          const name = participantMap.studentNames.get(
            participant.student_id
          );
          return (
            <div className="min-w-0">
              <p className="text-foreground">
                {name ?? shortId(participant.student_id)}
              </p>
              <p className="mt-0.5 font-mono text-xs text-secondary">
                {shortId(participant.student_id)}
              </p>
            </div>
          );
        },
      },
      {
        accessorKey: "status",
        header: "Status",
        cell: ({ row }) => (
          <div className="flex flex-col items-start gap-1.5">
            <div>
              <span className="sr-only">Lifecycle: </span>
              <StatusBadge
                tone={monitoringStatusBadgeVariant(row.original.status)}
              >
                {monitoringStatusLabel(row.original.status)}
              </StatusBadge>
            </div>
            <div>
              <span className="sr-only">Calibration: </span>
              <StatusBadge
                tone={calibrationStatusBadgeVariant(
                  row.original.calibration_status
                )}
              >
                {calibrationStatusLabel(row.original.calibration_status)}
              </StatusBadge>
            </div>
          </div>
        ),
      },
      {
        accessorKey: "worker_state",
        header: "Worker state",
        cell: ({ row }) => {
          const running =
            row.original.worker_available &&
            row.original.worker_state === "running";
          return (
            <div className="space-y-1">
              <StatusBadge tone={running ? "success" : "neutral"}>
                {running ? "Running" : "Unavailable"}
              </StatusBadge>
              <p className="text-xs text-secondary">
                State:{" "}
                <span className="font-mono">
                  {row.original.worker_state || "unknown"}
                </span>
              </p>
            </div>
          );
        },
      },
      {
        accessorKey: "started_at",
        header: "Started",
        meta: { className: "hidden xl:table-cell whitespace-nowrap" },
        cell: ({ row }) =>
          row.original.started_at
            ? formatDateTime(row.original.started_at)
            : "Not started",
      },
      {
        id: "actions",
        header: "",
        meta: { className: "whitespace-nowrap text-right" },
        cell: ({ row }) => (
          <Button asChild variant="secondary" size="sm">
            <Link
              href={`${basePath}/monitoring/${row.original.id}?exam_session_id=${examSessionId}`}
            >
              View
            </Link>
          </Button>
        ),
      },
    ],
    [
      basePath,
      examSessionId,
      participantMap.participantsById,
      participantMap.studentNames,
    ]
  );

  const total = query.data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / MONITORING_PAGE_SIZE));
  const refresh = () => {
    void queryClient.invalidateQueries({
      queryKey: monitoringQueryKeys.all,
    });
  };

  const optionsTotal = examSessionOptions.data?.total ?? 0;
  const optionsShown = examSessionOptions.data?.items.length ?? 0;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Monitoring"
        description="Saved monitoring sessions, lifecycle state, and worker availability."
        actions={
          <Button variant="secondary" onClick={refresh}>
            <RefreshCw className="mr-2 h-4 w-4" aria-hidden="true" />
            Refresh
          </Button>
        }
      />

      <Card>
        <CardHeader>
          <CardTitle>Monitoring sessions</CardTitle>
          <CardDescription>
            Select an exam session to view its monitoring sessions.
          </CardDescription>
        </CardHeader>
        <div className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-end sm:justify-between">
          <FilterGroup label="Exam session" className="w-full max-w-xl">
            <Select
              value={examSessionId || undefined}
              onValueChange={(value) => {
                setExamSessionId(value);
                setPage(1);
              }}
              disabled={examSessionOptions.isLoading}
            >
              <SelectTrigger
                id="monitoring-exam-session"
                aria-label="Exam session"
              >
                <SelectValue placeholder="Select exam session" />
              </SelectTrigger>
              <SelectContent>
                {(examSessionOptions.data?.items ?? []).map((session) => (
                  <SelectItem key={session.id} value={session.id}>
                    {examTitles.get(session.exam_id) ??
                      shortId(session.exam_id)}{" "}
                    · {shortId(session.id)} ·{" "}
                    {formatDate(session.scheduled_start)}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            {examSessionOptions.isError && (
              <p role="alert" className="mt-1.5 text-sm text-danger">
                {getApiErrorMessage(examSessionOptions.error)}
              </p>
            )}
            {optionsTotal > optionsShown && optionsShown > 0 && (
              <p className="mt-1.5 text-xs text-secondary">
                Showing the {optionsShown} most recent exam sessions of{" "}
                {optionsTotal}.
              </p>
            )}
          </FilterGroup>
          {examSessionId && selectedExamSessionLabel && (
            <p className="text-xs text-secondary">
              Selected:{" "}
              <span className="font-medium text-foreground">
                {selectedExamSessionLabel}
              </span>
            </p>
          )}
        </div>

        <CardContent className="px-0 pb-0 pt-0">
          {!examSessionId ? (
            <EmptyState
              title="Select an exam session"
              description="Choose an exam session to view its monitoring sessions."
            />
          ) : (
            <DataTable
              columns={columns}
              data={query.data?.items ?? []}
              loading={query.isLoading}
              error={query.isError ? getApiErrorMessage(query.error) : null}
              onRetry={() => void query.refetch()}
              emptyTitle="No monitoring sessions found"
              emptyDescription="No monitoring session has been created for this exam session."
              page={page}
              pageCount={pageCount}
              total={query.data ? total : undefined}
              itemLabel="monitoring sessions"
              onPageChange={setPage}
            />
          )}
        </CardContent>
      </Card>
    </div>
  );
}
