"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Archive,
  ArrowLeft,
  Pencil,
  Send,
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
import { examsApi, type ExamUpdateInput } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime } from "@/lib/format";
import {
  EXAM_STATUS_BADGE_VARIANT,
  examStatusLabel,
} from "@/features/exams/constants";
import { examsQueryKeys, useExam } from "@/features/exams/queries";
import { ExamFormDialog } from "@/features/exams/exam-form-dialog";

interface ExamDetailProps {
  examId: string;
}

type ConfirmAction = "publish" | "archive" | "delete" | null;

export function ExamDetail({ examId }: ExamDetailProps) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const query = useExam(examId);
  const [editOpen, setEditOpen] = useState(false);
  const [confirmAction, setConfirmAction] = useState<ConfirmAction>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: examsQueryKeys.all });
    void queryClient.invalidateQueries({ queryKey: ["admin", "dashboard"] });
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
    <Button asChild variant="secondary" size="sm">
      <Link href="/admin/exams">
        <ArrowLeft className="mr-2 h-4 w-4" />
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
  const canPublish = exam.status === "draft";
  const canArchive =
    exam.status === "draft" || exam.status === "published";
  const pending = statusMutation.isPending || deleteMutation.isPending;

  const confirmCopy = {
    publish: {
      title: "Publish exam",
      description: `Publish "${exam.title}"? Its status will change to published.`,
      label: "Publish",
    },
    archive: {
      title: "Archive exam",
      description: `Archive "${exam.title}"? Archived exams cannot be moved to another status.`,
      label: "Archive",
    },
    delete: {
      title: "Delete exam",
      description: `Delete "${exam.title}"? This is not allowed if the exam has sessions.`,
      label: "Delete",
    },
  }[confirmAction ?? "publish"];

  return (
    <div className="space-y-6">
      <div>{backButton}</div>

      <PageHeader
        title={exam.title}
        description="Exam details, schedule, and status actions."
        actions={
          <>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setEditOpen(true)}
            >
              <Pencil className="mr-2 h-4 w-4" />
              Edit
            </Button>
            {canPublish && (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setConfirmAction("publish")}
                disabled={pending}
              >
                <Send className="mr-2 h-4 w-4" />
                Publish
              </Button>
            )}
            {canArchive && (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setConfirmAction("archive")}
                disabled={pending}
              >
                <Archive className="mr-2 h-4 w-4" />
                Archive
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
          <CardTitle>Exam details</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid gap-x-8 gap-y-5 sm:grid-cols-2">
            <div>
              <dt className="text-sm text-secondary">Status</dt>
              <dd className="mt-1">
                <Badge
                  variant={
                    EXAM_STATUS_BADGE_VARIANT[exam.status] ?? "default"
                  }
                >
                  {examStatusLabel(exam.status)}
                </Badge>
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Duration</dt>
              <dd className="mt-1 text-sm text-foreground">
                {exam.duration_minutes} minutes
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Scheduled start</dt>
              <dd className="mt-1 text-sm text-foreground">
                {formatDateTime(exam.scheduled_start)}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Scheduled end</dt>
              <dd className="mt-1 text-sm text-foreground">
                {formatDateTime(exam.scheduled_end)}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Created</dt>
              <dd className="mt-1 text-sm text-foreground">
                {formatDateTime(exam.created_at)}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Last updated</dt>
              <dd className="mt-1 text-sm text-foreground">
                {formatDateTime(exam.updated_at)}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Created by</dt>
              <dd className="mt-1 break-all font-mono text-xs text-foreground">
                {exam.created_by}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Exam ID</dt>
              <dd className="mt-1 break-all font-mono text-xs text-foreground">
                {exam.id}
              </dd>
            </div>
            <div className="sm:col-span-2">
              <dt className="text-sm text-secondary">Description</dt>
              <dd className="mt-1 whitespace-pre-wrap text-sm text-foreground">
                {exam.description || (
                  <span className="text-secondary">
                    No description provided.
                  </span>
                )}
              </dd>
            </div>
          </dl>
        </CardContent>
      </Card>

      <ExamFormDialog
        open={editOpen}
        onOpenChange={setEditOpen}
        exam={exam}
      />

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
