"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  ArrowLeft,
  Ban,
  CheckCircle2,
  Pencil,
  Play,
  Trash2,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import {
  examSessionsApi,
  type ExamSessionUpdateInput,
} from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime, shortId } from "@/lib/format";
import { useExam } from "@/features/exams/queries";
import {
  EXAM_SESSION_STATUS_BADGE_VARIANT,
  canCancelSession,
  canFinishSession,
  canStartSession,
  examSessionStatusLabel,
} from "@/features/exam-sessions/constants";
import { examSessionsQueryKeys, useExamSession } from "@/features/exam-sessions/queries";
import { ExamSessionFormDialog } from "@/features/exam-sessions/exam-session-form-dialog";
import { SessionParticipants } from "@/features/participants/session-participants";

type ConfirmAction = "start" | "finish" | "cancel" | "delete" | null;

export function SupervisorExamSessionDetail({ sessionId }: { sessionId: string }) {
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
  };

  const statusMutation = useMutation({
    mutationFn: (payload: ExamSessionUpdateInput) =>
      examSessionsApi.update(sessionId, payload),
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
        router.push("/supervisor/exams");
        return;
      }
      const nextStatus =
        confirmAction === "start"
          ? "running"
          : confirmAction === "finish"
            ? "finished"
            : confirmAction === "cancel"
              ? "cancelled"
              : null;
      if (!nextStatus) return;
      await statusMutation.mutateAsync({ status: nextStatus });
      toast.success(
        nextStatus === "running"
          ? "Session started."
          : nextStatus === "finished"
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
    <Button asChild variant="secondary" size="sm">
      <Link href="/supervisor/exams">
        <ArrowLeft className="mr-2 h-4 w-4" />
        Back to exam sessions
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
  const pending = statusMutation.isPending || deleteMutation.isPending;

  const confirmCopy = {
    start: {
      title: "Start session",
      description: `Start this session? The status will change to running.`,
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
      <div>{backButton}</div>

      <PageHeader
        title={examTitle}
        description="Session schedule, lifecycle, and participants."
        actions={
          <>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setEditOpen(true)}
            >
              <Pencil className="mr-2 h-4 w-4" />
              Edit schedule
            </Button>
            {canStartSession(session.status) && (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setConfirmAction("start")}
                disabled={pending}
              >
                <Play className="mr-2 h-4 w-4" />
                Start
              </Button>
            )}
            {canFinishSession(session.status) && (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setConfirmAction("finish")}
                disabled={pending}
              >
                <CheckCircle2 className="mr-2 h-4 w-4" />
                Finish
              </Button>
            )}
            {canCancelSession(session.status) && (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setConfirmAction("cancel")}
                disabled={pending}
              >
                <Ban className="mr-2 h-4 w-4" />
                Cancel
              </Button>
            )}
            <Button
              variant="danger"
              size="sm"
              onClick={() => setConfirmAction("delete")}
              disabled={pending}
            >
              <Trash2 className="mr-2 h-4 w-4" />
              Delete
            </Button>
          </>
        }
      />

      {actionError && (
        <div
          role="alert"
          className="rounded-md border border-danger/20 bg-danger/5 px-3 py-2 text-sm text-danger"
        >
          {actionError}
        </div>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Session details</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid gap-x-8 gap-y-5 sm:grid-cols-2">
            <div>
              <dt className="text-sm text-secondary">Status</dt>
              <dd className="mt-1">
                <Badge
                  variant={
                    EXAM_SESSION_STATUS_BADGE_VARIANT[session.status] ??
                    "default"
                  }
                >
                  {examSessionStatusLabel(session.status)}
                </Badge>
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Exam</dt>
              <dd className="mt-1 text-sm">
                <Link
                  href={`/supervisor/exams/${session.exam_id}`}
                  className="text-primary underline-offset-4 hover:underline"
                >
                  {examTitle}
                </Link>
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Scheduled start</dt>
              <dd className="mt-1 text-sm text-foreground">
                {formatDateTime(session.scheduled_start)}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Scheduled end</dt>
              <dd className="mt-1 text-sm text-foreground">
                {formatDateTime(session.scheduled_end)}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Started at</dt>
              <dd className="mt-1 text-sm text-foreground">
                {formatDateTime(session.started_at)}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Ended at</dt>
              <dd className="mt-1 text-sm text-foreground">
                {formatDateTime(session.ended_at)}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Created</dt>
              <dd className="mt-1 text-sm text-foreground">
                {formatDateTime(session.created_at)}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Last updated</dt>
              <dd className="mt-1 text-sm text-foreground">
                {formatDateTime(session.updated_at)}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Session ID</dt>
              <dd className="mt-1 break-all font-mono text-xs text-foreground">
                {session.id}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Exam ID</dt>
              <dd className="mt-1 break-all font-mono text-xs text-foreground">
                {session.exam_id}
              </dd>
            </div>
          </dl>
        </CardContent>
      </Card>

      <SessionParticipants sessionId={sessionId} />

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

export { SupervisorExamSessionDetail as ExamSessionDetail };
export { SupervisorExamSessionDetail as SupervisorExamSession };
