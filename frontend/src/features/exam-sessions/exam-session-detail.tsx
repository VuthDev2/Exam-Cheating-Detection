"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Activity,
  ArrowLeft,
  Ban,
  CheckCircle2,
  Copy,
  Pencil,
  Play,
  Trash2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { AlertMessage } from "@/components/feedback/alert-message";
import { DangerZone } from "@/components/feedback/danger-zone";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { examSessionsApi } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import { shortId } from "@/lib/format";
import { useExam } from "@/features/exams/queries";
import {
  canCancelSession,
  canFinishSession,
  canStartSession,
  examSessionStatusLabel,
} from "@/features/exam-sessions/constants";
import { examSessionsQueryKeys, useExamSession } from "@/features/exam-sessions/queries";
import { ExamSessionFormDialog } from "@/features/exam-sessions/exam-session-form-dialog";
import { SessionOverview } from "@/features/exam-sessions/session-overview";
import { SessionMonitoringRecords } from "@/features/exam-sessions/session-monitoring-records";
import { SessionParticipants } from "@/features/participants/session-participants";
import { SessionSupervisors } from "@/features/exam-sessions/session-supervisors";

type ConfirmAction = "start" | "finish" | "cancel" | "delete" | null;

export function ExamSessionDetail({
  sessionId,
  context = "admin",
}: {
  sessionId: string;
  context?: "admin" | "supervisor";
}) {
  const isSupervisor = context === "supervisor";
  const listHref = isSupervisor ? "/supervisor/exams" : "/admin/exam-sessions";
  const backLabel = isSupervisor
    ? "Back to assigned exams"
    : "Back to exam sessions";
  const router = useRouter();
  const queryClient = useQueryClient();
  const query = useExamSession(sessionId);
  const exam = useExam(query.data?.exam_id);
  const [editOpen, setEditOpen] = useState(false);
  const [confirmAction, setConfirmAction] = useState<ConfirmAction>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const invalidate = () => {
    void queryClient.invalidateQueries({
      queryKey: examSessionsQueryKeys.all,
    });
    void queryClient.invalidateQueries({ queryKey: ["admin", "dashboard"] });
    void queryClient.invalidateQueries({ queryKey: ["admin", "monitoring"] });
  };

  const lifecycleMutation = useMutation({
    mutationFn: (action: "start" | "finish" | "cancel") => {
      if (action === "start") return examSessionsApi.start(sessionId);
      if (action === "finish") return examSessionsApi.finish(sessionId);
      return examSessionsApi.cancel(sessionId);
    },
  });
  const deleteMutation = useMutation({
    mutationFn: () => examSessionsApi.remove(sessionId),
  });

  const handleConfirm = async () => {
    setActionError(null);
    try {
      if (confirmAction === "delete") {
        await deleteMutation.mutateAsync();
        toast.success("Exam session deleted.");
        invalidate();
        setConfirmAction(null);
        router.push(listHref);
        return;
      }
      if (
        confirmAction !== "start" &&
        confirmAction !== "finish" &&
        confirmAction !== "cancel"
      )
        return;
      await lifecycleMutation.mutateAsync(confirmAction);
      toast.success(
        confirmAction === "start"
          ? "Session started."
          : confirmAction === "finish"
            ? "Session finished."
            : "Session cancelled."
      );
      setConfirmAction(null);
      invalidate();
    } catch (error) {
      const message = getApiErrorMessage(error);
      setActionError(message);
      toast.error(message);
      setConfirmAction(null);
    }
  };

  const backButton = (
    <Button asChild variant="ghost" size="sm" className="-ml-2">
      <Link href={listHref}>
        <ArrowLeft className="mr-1.5 h-4 w-4" aria-hidden="true" />
        {backLabel}
      </Link>
    </Button>
  );

  if (query.isLoading) {
    return (
      <div className="space-y-4">
        {backButton}
        <LoadingState label="Loading exam session…" />
      </div>
    );
  }

  if (query.isError || !query.data) {
    return (
      <div className="space-y-4">
        {backButton}
        <ErrorState
          message={
            query.isError
              ? getApiErrorMessage(query.error)
              : "Exam session not found."
          }
          onRetry={() => void query.refetch()}
        />
      </div>
    );
  }

  const session = query.data;
  const examTitle = exam.data?.title ?? shortId(session.exam_id);
  const pending = lifecycleMutation.isPending || deleteMutation.isPending;
  const terminal = session.status === "finished" || session.status === "cancelled";
  const canEditSchedule = session.status === "scheduled";

  const confirmCopy = {
    start: {
      title: "Start session",
      description:
        "Start this session? The status will change to running.",
      label: "Start session",
    },
    finish: {
      title: "Finish session",
      description:
        "Finish this session? The status will change to finished and cannot be changed back.",
      label: "Finish session",
    },
    cancel: {
      title: "Cancel session",
      description:
        "Cancel this session? The status will change to cancelled and cannot be changed back.",
      label: "Cancel session",
    },
    delete: {
      title: "Delete session",
      description:
        "Delete this exam session? This is not allowed when participants are assigned.",
      label: "Delete",
    },
  }[confirmAction ?? "start"];

  return (
    <div className="space-y-6">
      <PageHeader
        back={backButton}
        title={examTitle}
        description={
          isSupervisor
            ? "You monitor this session. Only administrators start, finish, or cancel it."
            : "You manage this session. Supervisors monitor it; students join and submit."
        }
        actions={
          isSupervisor ? (
            session.status === "running" ? (
              <Button asChild size="sm">
                <Link href={`/supervisor/monitoring?exam_session_id=${session.id}`}>
                  <Activity className="mr-2 h-4 w-4" aria-hidden="true" />
                  Live monitoring
                </Link>
              </Button>
            ) : undefined
          ) : (
            <>
              {session.status === "running" && (
                <Button asChild variant="secondary">
                  <Link href={`/admin/monitoring?exam_session_id=${session.id}`}>
                    <Activity className="mr-2 h-4 w-4" aria-hidden="true" />
                    Live monitoring
                  </Link>
                </Button>
              )}
              {canEditSchedule && (
                <Button
                  variant="secondary"
                  onClick={() => setEditOpen(true)}
                  disabled={pending}
                >
                  <Pencil className="mr-2 h-4 w-4" aria-hidden="true" />
                  Edit schedule
                </Button>
              )}
              {canStartSession(session.status) && (
                <Button
                  onClick={() => setConfirmAction("start")}
                  disabled={pending}
                >
                  <Play className="mr-2 h-4 w-4" aria-hidden="true" />
                  Start
                </Button>
              )}
              {canFinishSession(session.status) && (
                <Button
                  variant="secondary"
                  onClick={() => setConfirmAction("finish")}
                  disabled={pending}
                >
                  <CheckCircle2
                    className="mr-2 h-4 w-4"
                    aria-hidden="true"
                  />
                  Finish
                </Button>
              )}
              {canCancelSession(session.status) && (
                <Button
                  variant="secondary"
                  onClick={() => setConfirmAction("cancel")}
                  disabled={pending}
                  className="text-danger hover:text-danger"
                >
                  <Ban className="mr-2 h-4 w-4" aria-hidden="true" />
                  Cancel
                </Button>
              )}
            </>
          )
        }
      />

      {actionError && (
        <AlertMessage tone="danger" role="alert">
          {actionError}
        </AlertMessage>
      )}

      <div
        aria-label="Session lifecycle"
        className="grid gap-2 rounded-xl border border-border bg-surface p-3 shadow-subtle sm:grid-cols-3"
      >
        {[
          {
            step: 1,
            label: "Setup & roster",
            detail: "Assign students, supervisors, and share link",
            done: session.status !== "scheduled",
            active: session.status === "scheduled",
          },
          {
            step: 2,
            label: "Running & monitored",
            detail:
              session.status === "running"
                ? "Students can join and take exam"
                : session.status === "scheduled"
                  ? "Start session when ready"
                  : "Session ended",
            done: session.status === "finished" || session.status === "cancelled",
            active: session.status === "running",
          },
          {
            step: 3,
            label: "Finished & review",
            detail:
              session.status === "finished"
                ? "Review events & grade results"
                : session.status === "cancelled"
                  ? "Session cancelled"
                  : "Available after finish",
            done: session.status === "finished",
            active: session.status === "finished",
          },
        ].map((item) => (
          <div
            key={item.step}
            className={`flex items-center gap-3 rounded-lg border px-3 py-2.5 ${
              item.done
                ? "border-success/30 bg-success/5"
                : item.active
                  ? "border-primary/40 bg-primary-soft/30"
                  : "border-border/70 bg-background/50"
            }`}
          >
            <span
              className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${
                item.done
                  ? "bg-success text-white"
                  : item.active
                    ? "bg-primary text-white"
                    : "bg-border text-secondary"
              }`}
            >
              {item.done ? "✓" : item.step}
            </span>
            <div className="min-w-0">
              <p className="text-xs font-semibold text-foreground">{item.label}</p>
              <p className="truncate text-[11px] text-secondary">{item.detail}</p>
            </div>
          </div>
        ))}
      </div>

      {isSupervisor ? (
        terminal ? (
          <AlertMessage tone="info">
            This session is {examSessionStatusLabel(session.status).toLowerCase()}{" "}
            and read-only. Historical records stay available to view.
          </AlertMessage>
        ) : null
      ) : terminal ? (
        <AlertMessage tone="info">
          This session is {examSessionStatusLabel(session.status).toLowerCase()}{" "}
          and read-only. The schedule and lifecycle cannot change. Records are
          kept as history.
        </AlertMessage>
      ) : session.status === "running" ? (
        <AlertMessage tone="info">
          This session is running. The schedule cannot be edited while the
          session runs.
        </AlertMessage>
      ) : null}

      <SessionOverview
        session={session}
        examTitle={examTitle}
        examHref={isSupervisor ? undefined : `/admin/exams/${session.exam_id}`}
      />

      {session.allow_link_join && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-surface-subtle px-4 py-3 text-sm">
          <div>
            <p className="font-medium text-foreground">
              Shareable student exam link enabled
            </p>
            <p className="text-xs text-secondary">
              {session.join_code
                ? `Class join code: ${session.join_code}`
                : "Any signed-in student with this link can join."}
            </p>
          </div>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={() => {
              const link = `${window.location.origin}/student/exams/${session.id}`;
              void navigator.clipboard?.writeText(link).then(
                () => toast.success("Exam link copied to clipboard."),
                () => toast.error("Could not copy exam link.")
              );
            }}
          >
            <Copy className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            Copy exam link
          </Button>
        </div>
      )}

      {!isSupervisor && <SessionSupervisors sessionId={sessionId} />}

      <SessionParticipants sessionId={sessionId} context={context} />

      <SessionMonitoringRecords
        examSessionId={sessionId}
        basePath={isSupervisor ? "/supervisor" : "/admin"}
        reviewBasePath={
          isSupervisor ? "/supervisor/reviews" : "/admin/events"
        }
      />

      {!isSupervisor && (
        <DangerZone
          description={
            terminal
              ? "Finished and cancelled sessions are kept as history and cannot be deleted."
              : "Delete this exam session. Deletion is not allowed when participants are assigned."
          }
          action={
            <Button
              variant="destructive"
              onClick={() => setConfirmAction("delete")}
              disabled={pending || terminal}
            >
              <Trash2 className="mr-2 h-4 w-4" aria-hidden="true" />
              Delete
            </Button>
          }
        />
      )}

      <ExamSessionFormDialog
        open={editOpen}
        onOpenChange={setEditOpen}
        session={session}
      />

      <ConfirmDialog
        open={confirmAction !== null}
        onOpenChange={(open) => {
          if (!open) setConfirmAction(null);
        }}
        title={confirmCopy.title}
        description={confirmCopy.description}
        confirmLabel={confirmCopy.label}
        destructive={
          confirmAction === "delete" ||
          confirmAction === "finish" ||
          confirmAction === "cancel"
        }
        loading={pending}
        onConfirm={handleConfirm}
      />
    </div>
  );
}
