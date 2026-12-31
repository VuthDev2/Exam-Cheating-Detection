"use client";

import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Award, CalendarDays, ChevronRight, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { StatusBadge } from "@/components/ui/status-badge";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { EmptyState } from "@/components/feedback/empty-state";
import { AlertMessage } from "@/components/feedback/alert-message";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime } from "@/lib/format";
import {
  resultsQueryKeys,
  useMyResult,
  useMyResultReview,
  useMyResults,
} from "@/features/results/queries";
import { studentSurfaceClass } from "@/features/student/student-ui";
import { cn } from "@/lib/utils";

function scoreTone(percentage: number): "success" | "info" | "warning" {
  if (percentage >= 70) return "success";
  if (percentage >= 50) return "info";
  return "warning";
}

export function StudentResults() {
  const queryClient = useQueryClient();
  const listQuery = useMyResults();
  const [selectedAttemptId, setSelectedAttemptId] = useState<string | null>(
    null
  );
  const detailQuery = useMyResult(selectedAttemptId ?? undefined);
  const reviewQuery = useMyResultReview(selectedAttemptId ?? undefined);

  const refresh = () => {
    void queryClient.invalidateQueries({
      queryKey: resultsQueryKeys.myResults(),
    });
  };

  const isRefreshing = listQuery.isFetching && !listQuery.isLoading;
  const results = listQuery.data ?? [];

  return (
    <div className="space-y-8">
      <PageHeader
        title="My results"
        description="View grades and score breakdowns from your completed exams."
        actions={
          <Button
            variant="secondary"
            size="sm"
            onClick={refresh}
            disabled={isRefreshing || listQuery.isLoading}
            aria-label="Refresh results"
          >
            <RefreshCw
              className={`mr-2 h-4 w-4 ${isRefreshing ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            {isRefreshing ? "Refreshing…" : "Refresh"}
          </Button>
        }
      />

      {listQuery.isLoading ? (
        <div className={studentSurfaceClass}>
          <LoadingState label="Loading results…" />
        </div>
      ) : listQuery.isError ? (
        <div className={studentSurfaceClass}>
          <ErrorState
            message={getApiErrorMessage(listQuery.error)}
            onRetry={() => void listQuery.refetch()}
          />
        </div>
      ) : results.length === 0 ? (
        <div className={studentSurfaceClass}>
          <EmptyState
            icon={Award}
            title="No published results are available yet."
            description="Once your instructor grades and publishes an exam attempt, your score will appear here."
          />
        </div>
      ) : (
        <div className="grid gap-5 lg:grid-cols-[minmax(0,0.95fr)_minmax(0,1.05fr)] lg:items-start">
          <div className="space-y-2.5">
            {results.map((result) => {
              const selected = selectedAttemptId === result.attempt_id;
              return (
                <button
                  key={result.attempt_id}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => setSelectedAttemptId(result.attempt_id)}
                  className={cn(
                    studentSurfaceClass,
                    "flex w-full items-center justify-between gap-4 px-5 py-4 text-left transition-colors",
                    selected
                      ? "border-primary bg-primary-soft/35 ring-1 ring-inset ring-primary/30"
                      : "hover:border-border-strong hover:bg-background/60"
                  )}
                >
                  <div className="min-w-0 space-y-1">
                    <p className="truncate text-[15px] font-semibold text-foreground">
                      {result.exam_title}
                    </p>
                    <p className="text-xs text-secondary tabular-nums">
                      {result.awarded_marks} / {result.max_marks} marks
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <StatusBadge
                      tone={scoreTone(result.percentage)}
                      dot={false}
                    >
                      {result.percentage}%
                    </StatusBadge>
                    <ChevronRight
                      className="h-4 w-4 text-secondary"
                      aria-hidden="true"
                    />
                  </div>
                </button>
              );
            })}
          </div>

          <section
            aria-label="Result details"
            className={`${studentSurfaceClass} p-5 sm:p-6`}
          >
            {selectedAttemptId ? (
              detailQuery.isLoading ? (
                <LoadingState label="Loading result…" />
              ) : detailQuery.isError ? (
                <ErrorState
                  message={getApiErrorMessage(detailQuery.error)}
                  onRetry={() => void detailQuery.refetch()}
                />
              ) : detailQuery.data ? (
                <div className="space-y-5">
                  <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-4">
                    <div className="min-w-0">
                      <p className="text-xs font-semibold uppercase tracking-[0.08em] text-primary">
                        Exam result
                      </p>
                      <p className="mt-1 break-words text-lg font-semibold text-foreground">
                        {detailQuery.data.exam_title}
                      </p>
                    </div>
                    <StatusBadge tone={scoreTone(detailQuery.data.percentage)}>
                      {detailQuery.data.percentage}%
                    </StatusBadge>
                  </div>

                  <div className="rounded-lg bg-background p-4 ring-1 ring-inset ring-border/70">
                    <div className="flex items-baseline justify-between gap-3">
                      <p className="text-2xl font-bold tabular-nums text-foreground">
                        {detailQuery.data.awarded_marks} /{" "}
                        {detailQuery.data.max_marks}
                      </p>
                      <p className="text-sm font-medium text-secondary tabular-nums">
                        {detailQuery.data.percentage}%
                      </p>
                    </div>
                    <div
                      role="progressbar"
                      aria-label="Score percentage"
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-valuenow={Math.min(
                        100,
                        Math.max(0, detailQuery.data.percentage)
                      )}
                      className="mt-3 h-2 w-full overflow-hidden rounded-full bg-border/70"
                    >
                      <div
                        className="h-full rounded-full bg-primary transition-all duration-fast"
                        style={{
                          width: `${Math.min(100, Math.max(0, detailQuery.data.percentage))}%`,
                        }}
                      />
                    </div>
                  </div>

                  {detailQuery.data.published_at && (
                    <p className="flex items-center gap-1.5 text-xs text-secondary">
                      <CalendarDays
                        className="h-3.5 w-3.5 shrink-0"
                        aria-hidden="true"
                      />
                      Published {formatDateTime(detailQuery.data.published_at)}
                    </p>
                  )}

                  <div className="border-t border-border pt-4">
                    <h3 className="text-sm font-semibold text-foreground">
                      Answer review
                    </h3>
                    <p className="mt-0.5 text-xs text-secondary">
                      Your answer, marks, and feedback for each question.
                    </p>
                    {reviewQuery.isLoading ? (
                      <p className="mt-3 text-xs text-secondary">
                        Loading answer review…
                      </p>
                    ) : reviewQuery.isError ? (
                      <p className="mt-3 text-xs text-secondary">
                        Answer review is not available.
                      </p>
                    ) : (
                      <ul className="mt-3 space-y-3">
                        {(reviewQuery.data?.questions ?? []).map(
                          (question, index) => (
                            <li
                              key={question.question_id}
                              className="rounded-lg border border-border bg-background/60 p-3.5"
                            >
                              <div className="flex items-start justify-between gap-3">
                                <p className="text-sm font-medium text-foreground">
                                  {index + 1}. {question.prompt}
                                </p>
                                <StatusBadge
                                  tone={
                                    question.awarded_marks ===
                                    question.max_marks
                                      ? "success"
                                      : (question.awarded_marks ?? 0) === 0
                                        ? "warning"
                                        : "info"
                                  }
                                  dot={false}
                                >
                                  {question.awarded_marks ?? 0}/
                                  {question.max_marks}
                                </StatusBadge>
                              </div>
                              {question.selected_option_texts.length > 0 ? (
                                <p className="mt-2 text-xs text-secondary">
                                  Your answer:{" "}
                                  <span className="text-foreground">
                                    {question.selected_option_texts.join(", ")}
                                  </span>
                                </p>
                              ) : question.answer_text ? (
                                <p className="mt-2 whitespace-pre-wrap text-xs text-secondary">
                                  Your answer:{" "}
                                  <span className="text-foreground">
                                    {question.answer_text}
                                  </span>
                                </p>
                              ) : (
                                <p className="mt-2 text-xs text-secondary">
                                  No answer submitted.
                                </p>
                              )}
                              {question.feedback && (
                                <p className="mt-2 text-xs text-secondary">
                                  Feedback:{" "}
                                  <span className="text-foreground">
                                    {question.feedback}
                                  </span>
                                </p>
                              )}
                            </li>
                          )
                        )}
                      </ul>
                    )}
                  </div>
                </div>
              ) : (
                <AlertMessage tone="info">Result not available.</AlertMessage>
              )
            ) : (
              <EmptyState
                icon={Award}
                title="Select a result to view details."
                description="Choose any exam on the left to view your full score and publication timestamp."
              />
            )}
          </section>
        </div>
      )}
    </div>
  );
}
