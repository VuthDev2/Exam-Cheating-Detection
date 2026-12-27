"use client";

import { useState } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { AlertMessage } from "@/components/feedback/alert-message";
import { ApiError } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import { toast } from "sonner";
import {
  usePendingFinalization,
  useResult,
  usePublications,
  useFinalizeResult,
  usePublishResult,
} from "@/features/results/queries";

export function ResultFinalization() {
  const pendingQuery = usePendingFinalization();
  const [selectedAttemptId, setSelectedAttemptId] = useState<string | null>(
    null
  );
  const resultQuery = useResult(selectedAttemptId ?? undefined);
  const publicationsQuery = usePublications(selectedAttemptId ?? undefined);
  const finalizeMutation = useFinalizeResult();
  const publishMutation = usePublishResult();
  const [confirmPublish, setConfirmPublish] = useState(false);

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
      <h1 className="text-2xl font-semibold">Result finalization</h1>
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="space-y-2">
          <h2 className="text-lg font-semibold">Awaiting finalization</h2>
          {pending.length === 0 ? (
            <AlertMessage tone="info">
              No results are waiting for finalization.
            </AlertMessage>
          ) : (
            pending.map((item) => (
              <button
                key={item.attempt_id}
                type="button"
                aria-pressed={selectedAttemptId === item.attempt_id}
                onClick={() => setSelectedAttemptId(item.attempt_id)}
                className={`w-full rounded-lg border p-3 text-left ${
                  selectedAttemptId === item.attempt_id
                    ? "border-primary"
                    : "border-border"
                }`}
              >
                <p className="font-medium">{item.exam_title}</p>
                <p className="text-xs text-muted-foreground">
                  {item.grading_status}
                  {item.needs_review ? " · needs review" : ""}
                </p>
              </button>
            ))
          )}
        </div>

        <div className="space-y-3 rounded-lg border p-4">
          {selectedAttemptId ? (
            <>
              {resultQuery.isLoading ? (
                <LoadingState label="Loading result…" />
              ) : resultMissing ? (
                <>
                  <AlertMessage tone="info">
                    Finalize to create a result.
                  </AlertMessage>
                  <div className="flex gap-2">
                    <Button
                      onClick={() => void handleFinalize()}
                      disabled={finalizeMutation.isPending}
                    >
                      Finalize
                    </Button>
                  </div>
                </>
              ) : resultQuery.isError ? (
                <ErrorState
                  message={getApiErrorMessage(resultQuery.error)}
                  onRetry={() => void resultQuery.refetch()}
                />
              ) : resultQuery.data ? (
                <>
                  <p className="font-medium">
                    {resultQuery.data.awarded_marks} /{" "}
                    {resultQuery.data.max_marks}
                  </p>
                  <p className="text-sm text-muted-foreground">
                    {resultQuery.data.percentage}% ·{" "}
                    {resultQuery.data.status}
                    {resultQuery.data.needs_review
                      ? " · needs review"
                      : ""}
                  </p>
                  <div className="flex flex-wrap gap-2">
                    <Button
                      onClick={() => void handleFinalize()}
                      disabled={finalizeMutation.isPending}
                    >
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
                      Publish
                    </Button>
                    <Button asChild variant="secondary">
                      <Link href={`/admin/grading/${selectedAttemptId}`}>
                        Open manual grading
                      </Link>
                    </Button>
                  </div>
                  <div>
                    <h3 className="text-sm font-semibold">
                      Publication history
                    </h3>
                    {(publicationsQuery.data ?? []).length === 0 ? (
                      <p className="text-xs text-muted-foreground">
                        No publications yet.
                      </p>
                    ) : (
                      <ul className="text-xs text-muted-foreground">
                        {(publicationsQuery.data ?? []).map((item) => (
                          <li key={item.id}>
                            {new Date(item.published_at).toLocaleString()}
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
        </div>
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