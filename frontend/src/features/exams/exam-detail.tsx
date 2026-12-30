"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Archive,
  ArrowLeft,
  CalendarClock,
  Pencil,
  Send,
  Trash2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { DetailItem, DetailList } from "@/components/ui/detail-list";
import { StatusBadge } from "@/components/ui/status-badge";
import { PageHeader } from "@/components/ui/page-header";
import { AlertMessage } from "@/components/feedback/alert-message";
import { DangerZone } from "@/components/feedback/danger-zone";
import { EmptyState } from "@/components/feedback/empty-state";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { examsApi, type ExamUpdateInput } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime, shortId } from "@/lib/format";
import {
  EXAM_STATUS_BADGE_VARIANT,
  examStatusLabel,
} from "@/features/exams/constants";
import { examsQueryKeys, useExam } from "@/features/exams/queries";
import { ExamFormDialog } from "@/features/exams/exam-form-dialog";
import { ExamQuestions } from "@/features/exams/exam-questions";
import {
  examSessionsQueryKeys,
  useExamSessionsForExam,
} from "@/features/exam-sessions/queries";
import {
  examSessionStatusLabel,
  examSessionStatusTone,
} from "@/features/exam-sessions/constants";

interface ExamDetailProps {
  examId: string;
}

type ConfirmAction = "publish" | "archive" | "delete" | null;

export function ExamDetail({ examId }: ExamDetailProps) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const query = useExam(examId);
  const sessionsQuery = useExamSessionsForExam(examId);
  const [editOpen, setEditOpen] = useState(false);
  const [confirmAction, setConfirmAction] = useState<ConfirmAction>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: examsQueryKeys.all });
    void queryClient.invalidateQueries({ queryKey: examSessionsQueryKeys.examOptions });
    void queryClient.invalidateQueries({ queryKey: ["admin", "dashboard"] });
    void queryClient.invalidateQueries({
      queryKey: examSessionsQueryKeys.forExam(examId),
    });
  };

  const statusMutation = useMutation({
    mutationFn: (payload: ExamUpdateInput) =>
      examsApi.update(examId, payload),
  });
  const deleteMutation = useMutation({
    mutationFn: () => examsApi.remove(examId),
  });

  const handleConfirm = async () => {
    setActionError(null);
    try {
      if (confirmAction === "delete") {
        await deleteMutation.mutateAsync();
        toast.success("Exam deleted.");
        invalidate();
        setConfirmAction(null);
        router.push("/admin/exams");
        return;
      }
      if (confirmAction === "publish") {
        await statusMutation.mutateAsync({ status: "published" });
        toast.success("Exam published.");
      } else if (confirmAction === "archive") {
        await statusMutation.mutateAsync({ status: "archived" });
        toast.success("Exam archived.");
      }
      setConfirmAction(null);
      invalidate();
    } catch (error) {
      const message = getApiErrorMessage(error);
      setActionError(message);
      toast.error(message);
    }
  };

  const backButton = (
    <Button asChild variant="ghost" size="sm" className="-ml-2">
      <Link href="/admin/exams">
        <ArrowLeft className="mr-1.5 h-4 w-4" aria-hidden="true" />
        Back to exams
      </Link>
    </Button>
  );

  if (query.isLoading) {
    return (
      <div className="space-y-4">
        {backButton}
        <LoadingState label="Loading exam…" />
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
              : "Exam not found."
          }
          onRetry={() => void query.refetch()}
        />
      </div>
    );
  }

  const exam = query.data;
  const archived = exam.status === "archived";
  const canPublish = exam.status === "draft";
  const canArchive =
    exam.status === "draft" || exam.status === "published";
  const pending = statusMutation.isPending || deleteMutation.isPending;
  const relatedSessions = sessionsQuery.data?.items ?? [];
  const relatedTotal = sessionsQuery.data?.total ?? relatedSessions.length;
  const activeSessionCount = relatedSessions.filter(
    (session) =>
      session.status === "scheduled" || session.status === "running"
  ).length;

  const confirmCopy = {
    publish: {
      title: "Publish exam",
      description: `Publish "${exam.title}"? Its status will change to published.`,
      label: "Publish",
    },
    archive: {
      title: "Archive exam",
      description:
        `Archive "${exam.title}"? Archived exams are read-only, cannot return to another status, and cannot receive new sessions.` +
        (activeSessionCount > 0
          ? ` Existing scheduled or running sessions (${activeSessionCount}) remain available and are not cancelled.`
          : ""),
      label: "Archive",
    },
    delete: {
      title: "Delete exam",
      description: `Delete "${exam.title}"? This is not allowed if the exam has sessions.`,
      label: "Delete",
    },
  }[confirmAction ?? "publish"];

  const lifecycleNote =
    exam.status === "draft"
      ? "This exam is a draft. It cannot be scheduled or used by students until it is published."
      : exam.status === "published"
        ? "This exam is published. Its details are read-only. It can receive new sessions and can be archived, but it cannot return to draft."
        : "This exam is archived and read-only. No further edits or status changes are allowed. Existing sessions remain accessible.";

  return (
    <div className="space-y-6">
      <PageHeader
        back={backButton}
        title={exam.title}
        description="Examination record, schedule, lifecycle state, and related sessions."
        actions={
          <>
            {exam.status === "draft" && (
              <Button variant="secondary" onClick={() => setEditOpen(true)}>
                <Pencil className="mr-2 h-4 w-4" aria-hidden="true" />
                Edit
              </Button>
            )}
            {canPublish && (
              <Button
                onClick={() => setConfirmAction("publish")}
                disabled={pending}
              >
                <Send className="mr-2 h-4 w-4" aria-hidden="true" />
                Publish
              </Button>
            )}
            {canArchive && (
              <Button
                variant="secondary"
                onClick={() => setConfirmAction("archive")}
                disabled={pending}
              >
                <Archive className="mr-2 h-4 w-4" aria-hidden="true" />
                Archive
              </Button>
            )}
          </>
        }
      />

      {actionError && (
        <AlertMessage tone="danger" role="alert">
          {actionError}
        </AlertMessage>
      )}

      <div
        aria-label="Exam lifecycle"
        className="grid gap-2 rounded-xl border border-border bg-surface p-3 shadow-subtle sm:grid-cols-3"
      >
        {[
          {
            step: 1,
            label: "Author questions",
            detail: exam.status === "draft" ? "Add & edit questions below" : "Questions locked",
            done: exam.status !== "draft",
            active: exam.status === "draft",
          },
          {
            step: 2,
            label: "Publish exam",
            detail:
              exam.status === "draft"
                ? "Publish to allow scheduling"
                : exam.status === "published"
                  ? "Published & ready"
                  : "Archived",
            done: exam.status === "published" || exam.status === "archived",
            active: exam.status === "published" && relatedTotal === 0,
          },
          {
            step: 3,
            label: "Schedule sessions",
            detail:
              relatedTotal > 0
                ? `${relatedTotal} session${relatedTotal === 1 ? "" : "s"} scheduled`
                : "Create an exam session",
            done: relatedTotal > 0,
            active: exam.status === "published" && relatedTotal > 0,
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

      <div className="grid gap-5 xl:grid-cols-[1.15fr_0.85fr]">
        <Card>
          <CardHeader>
            <CardTitle>Exam details</CardTitle>
            <CardDescription>
              Saved examination metadata and lifecycle state.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <DetailList>
              <DetailItem label="Status">
                <StatusBadge
                  tone={
                    EXAM_STATUS_BADGE_VARIANT[exam.status] ?? "neutral"
                  }
                >
                  {examStatusLabel(exam.status)}
                </StatusBadge>
              </DetailItem>
              <DetailItem label="Duration">
                {exam.duration_minutes} minutes
              </DetailItem>
              <DetailItem label="Scheduled start">
                {formatDateTime(exam.scheduled_start)}
              </DetailItem>
              <DetailItem label="Scheduled end">
                {formatDateTime(exam.scheduled_end)}
              </DetailItem>
              <DetailItem label="Created">
                {formatDateTime(exam.created_at)}
              </DetailItem>
              <DetailItem label="Last updated">
                {formatDateTime(exam.updated_at)}
              </DetailItem>
              <DetailItem label="Created by" mono>
                {exam.created_by}
              </DetailItem>
              <DetailItem label="Exam ID" mono>
                {exam.id}
              </DetailItem>
              <DetailItem label="Description" wide>
                {exam.description || (
                  <span className="text-secondary">
                    No description provided.
                  </span>
                )}
              </DetailItem>
            </DetailList>
          </CardContent>
        </Card>

        <Card className="h-fit">
          <CardHeader>
            <CardTitle>Lifecycle</CardTitle>
            <CardDescription>
              Status changes follow backend transition rules.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <AlertMessage tone={exam.status === "draft" ? "warning" : "info"}>
              {lifecycleNote}
            </AlertMessage>
            <p className="text-xs leading-5 text-secondary">
              Only draft exams without sessions can be deleted. Published and
              archived exams are kept as history. Unpublishing is not
              supported.
            </p>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <CardTitle>Exam sessions</CardTitle>
            <CardDescription>
              Most recent sessions scheduled for this exam.
            </CardDescription>
          </div>
          <Button asChild variant="secondary" size="sm">
            <Link href="/admin/exam-sessions">Manage sessions</Link>
          </Button>
        </CardHeader>
        <CardContent className="px-0 pb-0 pt-0">
          {sessionsQuery.isLoading ? (
            <LoadingState label="Loading exam sessions…" />
          ) : sessionsQuery.isError ? (
            <ErrorState
              message={getApiErrorMessage(sessionsQuery.error)}
              onRetry={() => void sessionsQuery.refetch()}
            />
          ) : relatedSessions.length === 0 ? (
            <EmptyState
              icon={CalendarClock}
              title="No exam sessions yet"
              description="Create a session from Exam sessions to schedule this exam."
            />
          ) : (
            <>
              <ul className="divide-y divide-border">
                {relatedSessions.map((session) => (
                  <li
                    key={session.id}
                    className="flex flex-col gap-3 px-5 py-4 transition-colors duration-fast hover:bg-accent/50 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="min-w-0 space-y-1">
                      <Link
                        href={`/admin/exam-sessions/${session.id}`}
                        className="font-mono text-xs font-medium text-primary underline-offset-4 hover:underline"
                      >
                        Session {shortId(session.id)}
                      </Link>
                      <p className="text-xs text-secondary">
                        {formatDateTime(session.scheduled_start)} –{" "}
                        {formatDateTime(session.scheduled_end)}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2.5">
                      <StatusBadge
                        tone={examSessionStatusTone(session.status)}
                      >
                        {examSessionStatusLabel(session.status)}
                      </StatusBadge>
                      <Button asChild variant="secondary" size="sm">
                        <Link href={`/admin/exam-sessions/${session.id}`}>
                          View
                        </Link>
                      </Button>
                    </div>
                  </li>
                ))}
              </ul>
              {relatedTotal > relatedSessions.length && (
                <p className="border-t border-border px-5 py-3 text-xs text-secondary">
                  Showing {relatedSessions.length} of {relatedTotal} sessions.
                  Open Exam sessions to see all.
                </p>
              )}
            </>
          )}
        </CardContent>
      </Card>

      <ExamQuestions exam={exam} />

      <DangerZone
        description={
          exam.status === "draft"
            ? "Delete this draft exam. Deletion is only allowed when no exam sessions reference the exam."
            : "Published and archived exams cannot be deleted because they are retained as history. Archive published exams instead."
        }
        action={
          <Button
            variant="destructive"
            onClick={() => setConfirmAction("delete")}
            disabled={pending || exam.status !== "draft"}
          >
            <Trash2 className="mr-2 h-4 w-4" aria-hidden="true" />
            Delete
          </Button>
        }
      />

      {!archived && (
        <ExamFormDialog
          open={editOpen}
          onOpenChange={setEditOpen}
          exam={exam}
        />
      )}

      <ConfirmDialog
        open={confirmAction !== null}
        onOpenChange={(open) => {
          if (!open) setConfirmAction(null);
        }}
        title={confirmCopy.title}
        description={confirmCopy.description}
        confirmLabel={confirmCopy.label}
        destructive={confirmAction === "delete" || confirmAction === "archive"}
        loading={pending}
        onConfirm={handleConfirm}
      />
    </div>
  );
}
