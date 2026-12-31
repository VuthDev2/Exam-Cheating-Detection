"use client";

import { useState } from "react";
import Link from "next/link";
import {
  Award,
  CheckCircle2,
  ClipboardCheck,
  ListChecks,
  Send,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { StatusBadge } from "@/components/ui/status-badge";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { EmptyState } from "@/components/feedback/empty-state";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { AlertMessage } from "@/components/feedback/alert-message";
import { ApiError } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime } from "@/lib/format";
import { toast } from "sonner";
import {
  usePendingFinalization,
  useResult,
  usePublications,
  useScoreSummary,
  useGradeAttempt,
  useFinalizeResult,
  usePublishResult,
} from "@/features/results/queries";

export function ResultFinalization() {
  const pendingQuery = usePendingFinalization();
  const summaryQuery = useScoreSummary();
  const [selectedAttemptId, setSelectedAttemptId] = useState<string | null>(
    null
  );
  const resultQuery = useResult(selectedAttemptId ?? undefined);
  const publicationsQuery = usePublications(selectedAttemptId ?? undefined);
  const gradeMutation = useGradeAttempt();
  const finalizeMutation = useFinalizeResult();
  const publishMutation = usePublishResult();
  const [confirmPublish, setConfirmPublish] = useState(false);

  const handleGrade = async () => {
    if (!selectedAttemptId) return;
    try {
      const summary = await gradeMutation.mutateAsync(selectedAttemptId);
      toast.success(`Auto-grading complete: ${summary.status}.`);
    } catch (error) {
      toast.error(getApiErrorMessage(error));
    }
  };

  const handleFinalize = async () => {
    if (!selectedAttemptId) return;
    try {
      await finalizeMutation.mutateAsync(selectedAttemptId);
      toast.success("Result finalized.");
    } catch (error) {
      toast.error(getApiErrorMessage(error));
    }
  };

  const handlePublish = async () => {
    if (!selectedAttemptId) return;
    try {
      await publishMutation.mutateAsync(selectedAttemptId);
      toast.success("Result published.");
      setConfirmPublish(false);
    } catch (error) {
      toast.error(getApiErrorMessage(error));
    }
  };

  if (pendingQuery.isLoading) {
    return <LoadingState label="Loading pending results…" />;
  }
  if (pendingQuery.isError) {
    return (
      <ErrorState
        message={getApiErrorMessage(pendingQuery.error)}
        onRetry={() => void pendingQuery.refetch()}
      />
    );
  }

  const pending = pendingQuery.data ?? [];
  const resultMissing =
    resultQuery.isError &&
    resultQuery.error instanceof ApiError &&
    resultQuery.error.status === 404;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Result finalization"
        description="Review manual grading status, finalize scores, and publish results to students."
      />

      <Card>
        <CardHeader>
          <CardTitle>Score summary by exam</CardTitle>
          <CardDescription>
            Scores from final results that students can see.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {summaryQuery.isLoading ? (
            <LoadingState label="Loading score summary…" />
          ) : summaryQuery.isError ? (
            <p className="text-sm text-secondary">
              Score summary is not available right now.
            </p>
          ) : (summaryQuery.data ?? []).length === 0 ? (
            <p className="text-sm text-secondary">
              No final results yet.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-border text-xs uppercase tracking-wider text-secondary">
                    <th scope="col" className="py-2 pr-4 font-medium">
                      Exam
                    </th>
                    <th scope="col" className="py-2 pr-4 font-medium">
                      Published
                    </th>
                    <th scope="col" className="py-2 pr-4 font-medium">
                      Average
                    </th>
                    <th scope="col" className="py-2 pr-4 font-medium">
                      Highest
                    </th>
                    <th scope="col" className="py-2 font-medium">
                      Lowest
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {(summaryQuery.data ?? []).map((item) => (
                    <tr
                      key={item.exam_id}
                      className="border-b border-border/60 last:border-0"
                    >
                      <th
                        scope="row"
                        className="py-2 pr-4 font-medium text-foreground"
                      >
                        {item.exam_title}
                      </th>
                      <td className="py-2 pr-4 tabular-nums text-secondary">
                        {item.published_count}
                      </td>
                      <td className="py-2 pr-4 tabular-nums text-foreground">
                        {item.average_percentage}%
                      </td>
                      <td className="py-2 pr-4 tabular-nums text-foreground">
                        {item.highest_percentage}%
                      </td>
                      <td className="py-2 tabular-nums text-foreground">
                        {item.lowest_percentage}%
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      <div className="grid gap-5 lg:grid-cols-[0.95fr_1.05fr] lg:items-start">
        <Card>
          <CardHeader>
            <CardTitle>Awaiting finalization</CardTitle>
            <CardDescription>
              Select an exam attempt to grade, finalize, or publish.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {pending.length === 0 ? (
              <EmptyState
                icon={Award}
                title="All caught up"
                description="No results are waiting for finalization."
              />
            ) : (
              pending.map((item) => {
                const selected = selectedAttemptId === item.attempt_id;
                const graded = item.grading_status === "graded";
                return (
                  <button
                    key={item.attempt_id}
                    type="button"
                    aria-pressed={selected}
                    onClick={() => setSelectedAttemptId(item.attempt_id)}
                    className={`w-full rounded-xl border p-3.5 text-left transition-colors ${
                      selected
                        ? "border-primary bg-primary-soft/30 ring-1 ring-primary/20"
                        : "border-border bg-background/50 hover:border-border-strong hover:bg-accent/50"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <p className="font-medium text-foreground">
                        {item.exam_title}
                      </p>
                      <StatusBadge tone={graded ? "success" : "warning"}>
                        {graded ? "Ready" : "Pending"}
                      </StatusBadge>
                    </div>
                    <p className="mt-1 text-xs text-secondary">
                      {item.grading_status}
                      {item.needs_review ? " · needs review" : ""}
                    </p>
                  </button>
                );
              })
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Result details</CardTitle>
            <CardDescription>
              Finalize calculates the official score; publishing makes it visible to the student.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {selectedAttemptId ? (
              <>
                {resultQuery.isLoading ? (
                  <LoadingState label="Loading result…" />
                ) : resultMissing ? (
                  <div className="space-y-4">
                    <AlertMessage tone="info">
                      Finalize to create a result.
                    </AlertMessage>
                    <p className="text-xs text-secondary">
                      Run auto-grading first to score objective questions.
                    </p>
                    <div className="flex flex-wrap gap-2">
                      <Button
                        variant="secondary"
                        onClick={() => void handleGrade()}
                        disabled={gradeMutation.isPending}
                      >
                        <ListChecks
                          className="mr-1.5 h-4 w-4"
                          aria-hidden="true"
                        />
                        Run auto-grading
                      </Button>
                      <Button
                        onClick={() => void handleFinalize()}
                        disabled={finalizeMutation.isPending}
                      >
                        <CheckCircle2
                          className="mr-1.5 h-4 w-4"
                          aria-hidden="true"
                        />
                        Finalize
                      </Button>
                      <Button asChild variant="secondary">
                        <Link href={`/admin/grading/${selectedAttemptId}`}>
                          <ClipboardCheck
                            className="mr-1.5 h-4 w-4"
                            aria-hidden="true"
                          />
                          Open manual grading
                        </Link>
                      </Button>
                    </div>
                  </div>
                ) : resultQuery.isError ? (
                  <ErrorState
                    message={getApiErrorMessage(resultQuery.error)}
                    onRetry={() => void resultQuery.refetch()}
                  />
                ) : resultQuery.data ? (
                  <>
                    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-background/60 p-4">
                      <div>
                        <p className="text-xs font-medium uppercase tracking-wider text-secondary">
                          Total score
                        </p>
                        <p className="mt-1 text-2xl font-semibold tabular-nums text-foreground">
                          {resultQuery.data.awarded_marks} /{" "}
                          {resultQuery.data.max_marks}
                        </p>
                        <p className="mt-0.5 text-sm text-secondary">
                          {resultQuery.data.percentage}% ·{" "}
                          {resultQuery.data.status}
                          {resultQuery.data.needs_review
                            ? " · needs review"
                            : ""}
                        </p>
                      </div>
                      <StatusBadge
                        tone={
                          resultQuery.data.status === "published"
                            ? "success"
                            : "info"
                        }
                      >
                        {resultQuery.data.status === "published"
                          ? "Visible to student"
                          : "Draft result"}
                      </StatusBadge>
                    </div>

                    <div className="flex flex-wrap gap-2">
                      <Button
                        onClick={() => void handleFinalize()}
                        disabled={finalizeMutation.isPending}
                      >
                        <CheckCircle2
                          className="mr-1.5 h-4 w-4"
                          aria-hidden="true"
                        />
                        Finalize
                      </Button>
                      <Button
                        variant="secondary"
                        onClick={() => setConfirmPublish(true)}
                        disabled={
                          publishMutation.isPending ||
                          resultQuery.data.status === "published"
                        }
                      >
                        <Send className="mr-1.5 h-4 w-4" aria-hidden="true" />
                        Publish
                      </Button>
                      <Button asChild variant="secondary">
                        <Link href={`/admin/grading/${selectedAttemptId}`}>
                          <ClipboardCheck
                            className="mr-1.5 h-4 w-4"
                            aria-hidden="true"
                          />
                          Open manual grading
                        </Link>
                      </Button>
                    </div>

                    <div className="border-t border-border pt-4">
                      <h3 className="text-sm font-semibold text-foreground">
                        Publication history
                      </h3>
                      {(publicationsQuery.data ?? []).length === 0 ? (
                        <p className="mt-1 text-xs text-secondary">
                          No publications yet.
                        </p>
                      ) : (
                        <ul className="mt-2 space-y-1 text-xs text-secondary">
                          {(publicationsQuery.data ?? []).map((item) => (
                            <li key={item.id}>
                              Published {formatDateTime(item.published_at)}
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  </>
                ) : (
                  <AlertMessage tone="info">
                    Finalize to create a result.
                  </AlertMessage>
                )}
              </>
            ) : (
              <AlertMessage tone="info">
                Select an attempt to manage its result.
              </AlertMessage>
            )}
          </CardContent>
        </Card>
      </div>

      <ConfirmDialog
        open={confirmPublish}
        onOpenChange={setConfirmPublish}
        title="Publish result"
        description="Publish this result to the student? This action is recorded."
        confirmLabel="Publish"
        loading={publishMutation.isPending}
        onConfirm={() => void handlePublish()}
      />
    </div>
  );
}
