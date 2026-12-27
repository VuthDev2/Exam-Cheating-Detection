"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import type { ColumnDef } from "@tanstack/react-table";
import { useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  CalendarClock,
  LayoutGrid,
  List,
  Megaphone,
  Monitor,
  RefreshCw,
  Search,
  Send,
} from "lucide-react";
import { Input } from "@/components/ui/input";
import { DataTable } from "@/components/data-table/data-table";
import { FilterGroup } from "@/components/data-table/table-toolbar";
import { EmptyState } from "@/components/feedback/empty-state";
import { MetricCard } from "@/features/dashboard/metric-card";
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
import { LiveCameraFeed } from "@/features/monitoring/live-camera-feed";
import { useMonitoringSocket } from "@/hooks/use-monitoring-socket";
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
  const [viewMode, setViewMode] = useState<"table" | "grid">("table");
  const [searchTerm, setSearchTerm] = useState("");
  const [statusFilter, setStatusFilter] = useState<
    "all" | "live" | "attention" | "ended"
  >("all");
  const [announcement, setAnnouncement] = useState("");
  const [announcementSent, setAnnouncementSent] = useState<string | null>(null);

  const examSessionOptions = useMonitoringExamSessionOptions();
  const examOptions = useExamOptions();
  const query = useMonitoringSessions(examSessionId, page);
  const participantMap = useParticipantMap(examSessionId);

  const { sendMessage, connected: wsConnected } = useMonitoringSocket(
    examSessionId ? [`exam-session:${examSessionId}`] : [],
    () => {
      void queryClient.invalidateQueries({
        queryKey: monitoringQueryKeys.all,
      });
    }
  );

  const rawItems = useMemo(() => query.data?.items ?? [], [query.data?.items]);
  const filteredItems = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    return rawItems.filter((item) => {
      if (statusFilter === "live") {
        if (
          item.status !== "monitoring" &&
          item.status !== "calibrating" &&
          item.status !== "connecting"
        ) {
          return false;
        }
      } else if (statusFilter === "attention") {
        if (item.status !== "failed" && item.status !== "disconnected") {
          return false;
        }
      } else if (statusFilter === "ended") {
        if (item.status !== "ended") return false;
      }
      if (!q) return true;
      const participant = participantMap.participantsById.get(
        item.participant_id
      );
      const name = participant
        ? (participantMap.studentNames.get(participant.student_id) ?? "")
        : "";
      return (
        name.toLowerCase().includes(q) ||
        item.id.toLowerCase().includes(q) ||
        item.participant_id.toLowerCase().includes(q)
      );
    });
  }, [rawItems, searchTerm, statusFilter, participantMap]);

  const handleBroadcast = (event: React.FormEvent) => {
    event.preventDefault();
    const trimmed = announcement.trim();
    if (!trimmed || !examSessionId) return;
    const ok = sendMessage({
      action: "chat_message",
      channel: `exam-session:${examSessionId}`,
      text: trimmed,
    });
    if (ok) {
      setAnnouncement("");
      setAnnouncementSent("Announcement sent to all students.");
      window.setTimeout(() => setAnnouncementSent(null), 3000);
    }
  };

  const examTitles = useMemo(() => {
    const map = new Map<string, string>();
    for (const exam of examOptions.data ?? []) {
      map.set(exam.id, exam.title);
    }
    return map;
  }, [examOptions.data]);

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
        <div className="flex flex-col gap-4 p-5 sm:flex-row sm:items-center">
          <span
            aria-hidden="true"
            className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary"
          >
            <Activity className="h-5 w-5" />
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="text-section-title text-foreground">
              Choose an exam session
            </h2>
            <p className="mt-1 text-description text-secondary">
              Monitoring sessions are grouped by exam session. Pick one to
              see its sessions, lifecycle state, and worker status.
            </p>
          </div>
          <FilterGroup label="Exam session" className="w-full sm:w-auto">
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
                className="w-full sm:min-w-72"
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
        </div>
      </Card>

      <section
        aria-label="Monitoring summary"
        className="grid gap-4 sm:grid-cols-3"
      >
        <MetricCard
          label="Exam sessions available"
          value={optionsTotal}
          loading={examSessionOptions.isLoading}
          error={examSessionOptions.isError}
          icon={CalendarClock}
          hint="Exam sessions you can view"
        />
        <MetricCard
          label="Monitoring sessions"
          value={examSessionId ? total : null}
          loading={Boolean(examSessionId) && query.isLoading}
          error={Boolean(examSessionId) && query.isError}
          icon={Activity}
          hint={
            examSessionId
              ? "Saved sessions for the selected exam session"
              : "Select an exam session first"
          }
        />
        <MetricCard
          label="Selected exam session"
          value={examSessionId ? shortId(examSessionId) : null}
          icon={Monitor}
          hint={
            examSessionId
              ? "Change the selection with the picker above"
              : "No exam session selected"
          }
        />
      </section>

      <Card>
        <CardHeader>
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <CardTitle>Monitoring sessions</CardTitle>
              <CardDescription>
                Select an exam session to view its monitoring sessions.
              </CardDescription>
            </div>
            {examSessionId && query.data && (
              <div className="flex flex-wrap items-center gap-2">
                <div
                  role="group"
                  aria-label="View mode"
                  className="inline-flex rounded-lg border border-border bg-background p-0.5"
                >
                  <button
                    type="button"
                    onClick={() => setViewMode("table")}
                    aria-pressed={viewMode === "table"}
                    className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                      viewMode === "table"
                        ? "bg-surface text-foreground shadow-subtle"
                        : "text-secondary hover:text-foreground"
                    }`}
                  >
                    <List className="h-3.5 w-3.5" aria-hidden="true" />
                    Table
                  </button>
                  <button
                    type="button"
                    onClick={() => setViewMode("grid")}
                    aria-pressed={viewMode === "grid"}
                    className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                      viewMode === "grid"
                        ? "bg-surface text-foreground shadow-subtle"
                        : "text-secondary hover:text-foreground"
                    }`}
                  >
                    <LayoutGrid className="h-3.5 w-3.5" aria-hidden="true" />
                    Live grid
                  </button>
                </div>
                <span className="shrink-0 rounded-full border border-border bg-accent px-3 py-1 text-xs font-medium text-secondary">
                  {total} {total === 1 ? "session" : "sessions"}
                </span>
              </div>
            )}
          </div>
        </CardHeader>

        <CardContent className="px-0 pb-0 pt-0">
          {examSessionId && query.data && (
            <div className="space-y-3 border-b border-border bg-background/50 px-5 py-4">
              <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
                <div className="relative w-full lg:max-w-xs">
                  <Search
                    className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-secondary"
                    aria-hidden="true"
                  />
                  <Input
                    value={searchTerm}
                    onChange={(e) => setSearchTerm(e.target.value)}
                    placeholder="Search student name or ID…"
                    aria-label="Filter monitoring sessions"
                    className="pl-9"
                  />
                </div>
                <div
                  role="group"
                  aria-label="Filter by monitoring status"
                  className="flex flex-wrap gap-1.5"
                >
                  {(
                    [
                      { key: "all", label: "All" },
                      { key: "live", label: "Live now" },
                      { key: "attention", label: "Needs attention" },
                      { key: "ended", label: "Ended" },
                    ] as const
                  ).map((pill) => (
                    <button
                      key={pill.key}
                      type="button"
                      onClick={() => setStatusFilter(pill.key)}
                      aria-pressed={statusFilter === pill.key}
                      className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                        statusFilter === pill.key
                          ? "border-primary bg-primary text-white"
                          : "border-border bg-surface text-secondary hover:text-foreground"
                      }`}
                    >
                      {pill.label}
                    </button>
                  ))}
                </div>
              </div>

              <form
                onSubmit={handleBroadcast}
                className="flex flex-col gap-2 sm:flex-row sm:items-center"
              >
                <div className="relative flex-1">
                  <Megaphone
                    className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-primary"
                    aria-hidden="true"
                  />
                  <Input
                    value={announcement}
                    onChange={(e) => setAnnouncement(e.target.value)}
                    placeholder={
                      wsConnected
                        ? "Broadcast announcement to all students in this exam…"
                        : "Connecting live broadcast…"
                    }
                    disabled={!wsConnected}
                    aria-label="Broadcast announcement"
                    className="pl-9"
                  />
                </div>
                <Button
                  type="submit"
                  variant="secondary"
                  size="sm"
                  disabled={!wsConnected || announcement.trim().length === 0}
                >
                  <Send className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                  Broadcast
                </Button>
                {announcementSent && (
                  <span className="text-xs font-medium text-success">
                    {announcementSent}
                  </span>
                )}
              </form>
            </div>
          )}
          {!examSessionId ? (
            <EmptyState
              icon={Activity}
              title="Select an exam session"
              description="Choose an exam session above to view its monitoring sessions."
            />
          ) : viewMode === "grid" && filteredItems.length > 0 ? (
            <div className="grid gap-4 p-5 sm:grid-cols-2 lg:grid-cols-3">
              {filteredItems.map((item) => {
                const participant = participantMap.participantsById.get(
                  item.participant_id
                );
                const studentName = participant
                  ? participantMap.studentNames.get(participant.student_id) ??
                    shortId(participant.student_id)
                  : shortId(item.participant_id);
                const isLive =
                  item.status === "monitoring" || item.status === "calibrating";
                return (
                  <div
                    key={item.id}
                    className="flex flex-col justify-between gap-4 rounded-xl border border-border bg-background/60 p-4 transition-colors hover:border-border-strong"
                  >
                    <div className="space-y-2.5">
                      <LiveCameraFeed
                        monitoringSessionId={item.id}
                        isActive={isLive}
                        compact
                      />
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="truncate text-sm font-semibold text-foreground">
                            {studentName}
                          </p>
                          <p className="font-mono text-[11px] text-secondary">
                            {shortId(item.id)}
                          </p>
                        </div>
                        {isLive && (
                          <span className="inline-flex items-center gap-1.5 rounded-full bg-success/10 px-2 py-0.5 text-[11px] font-medium text-success-strong">
                            <span
                              aria-hidden="true"
                              className="h-1.5 w-1.5 animate-pulse rounded-full bg-success"
                            />
                            Live
                          </span>
                        )}
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        <StatusBadge
                          tone={monitoringStatusBadgeVariant(item.status)}
                        >
                          {monitoringStatusLabel(item.status)}
                        </StatusBadge>
                        <StatusBadge
                          tone={calibrationStatusBadgeVariant(
                            item.calibration_status
                          )}
                          dot={false}
                        >
                          {calibrationStatusLabel(item.calibration_status)}
                        </StatusBadge>
                      </div>
                      <p className="text-xs text-secondary">
                        Started:{" "}
                        {item.started_at
                          ? formatDateTime(item.started_at)
                          : "Not started"}
                      </p>
                    </div>
                    <Button asChild variant="secondary" size="sm" className="w-full">
                      <Link
                        href={`${basePath}/monitoring/${item.id}?exam_session_id=${examSessionId}`}
                      >
                        Inspect &amp; Chat
                      </Link>
                    </Button>
                  </div>
                );
              })}
            </div>
          ) : (
            <DataTable
              columns={columns}
              data={filteredItems}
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
