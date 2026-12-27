"use client";

import { useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { AlertMessage } from "@/components/feedback/alert-message";
import { getApiErrorMessage } from "@/lib/api/errors";
import { toast } from "sonner";
import {
  useManualGrading,
  useSaveManualGrade,
} from "@/features/grading/queries";
import type { ManualGradingQuestion } from "@/types";

export function ManualGrading({ attemptId }: { attemptId: string }) {
  const query = useManualGrading(attemptId);
  const saveMutation = useSaveManualGrade(attemptId);
  const [filter, setFilter] = useState<"all" | "pending" | "completed">(
    "pending"
  );
  const [selectedQuestionId, setSelectedQuestionId] = useState<string | null>(
    null
  );
  const [marks, setMarks] = useState<string>("");
  const [feedback, setFeedback] = useState<string>("");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);

  const questions = useMemo(
    () => query.data?.questions ?? [],
    [query.data]
  );
  const filtered = useMemo(() => {
    if (filter === "pending") {
      return questions.filter((q) => q.grading_status !== "graded");
    }
    if (filter === "completed") {
      return questions.filter((q) => q.grading_status === "graded");
    }
    return questions;
  }, [questions, filter]);

  const selected =
    questions.find((q) => q.question_id === selectedQuestionId) ?? null;

  const selectQuestion = (question: ManualGradingQuestion) => {
    setSelectedQuestionId(question.question_id);
    setMarks(
      question.awarded_marks === null ? "" : String(question.awarded_marks)
    );
    setFeedback(question.feedback ?? "");
    setValidationError(null);
  };

  const validate = (): string | null => {
    if (!selected) return "Select a question.";
    const value = Number(marks);
    if (!Number.isInteger(value) || value < 0 || value > selected.max_marks) {
      return `Marks must be between 0 and ${selected.max_marks}.`;
    }
    return null;
  };

  const save = async () => {
    if (!selected) return;
    const error = validate();
    if (error) {
      setValidationError(error);
      toast.error(error);
      return;
    }
    setValidationError(null);
    try {
      await saveMutation.mutateAsync({
        questionId: selected.question_id,
        awarded_marks: Number(marks),
        feedback: feedback.trim() === "" ? null : feedback.trim(),
      });
      toast.success("Grade saved.");
      setConfirmOpen(false);
    } catch (error) {
      toast.error(getApiErrorMessage(error));
    }
  };

  const handleSaveClick = () => {
    if (!selected) return;
    if (selected.awarded_marks !== null) {
      setConfirmOpen(true);
      return;
    }
    void save();
  };

  if (query.isLoading) {
    return <LoadingState label="Loading grading…" />;
  }
  if (query.isError || !query.data) {
    return (
      <ErrorState
        message={
          query.isError
            ? getApiErrorMessage(query.error)
            : "Grading not found."
        }
        onRetry={() => void query.refetch()}
      />
    );
  }

  const summary = query.data;

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">Manual grading</h1>
      <div className="rounded-lg border p-4">
        <p className="text-sm text-muted-foreground">
          Status: {summary.status}
        </p>
        <p className="text-sm text-muted-foreground">
          Total: {summary.total_awarded_marks} / {summary.total_max_marks}
        </p>
      </div>

      <div className="flex gap-2" role="group" aria-label="Filter questions">
        <Button
          variant={filter === "pending" ? "primary" : "secondary"}
          size="sm"
          aria-pressed={filter === "pending"}
          onClick={() => setFilter("pending")}
        >
          Pending
        </Button>
        <Button
          variant={filter === "completed" ? "primary" : "secondary"}
          size="sm"
          aria-pressed={filter === "completed"}
          onClick={() => setFilter("completed")}
        >
          Completed
        </Button>
        <Button
          variant={filter === "all" ? "primary" : "secondary"}
          size="sm"
          aria-pressed={filter === "all"}
          onClick={() => setFilter("all")}
        >
          All
        </Button>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="space-y-2">
          {filtered.length === 0 ? (
            <AlertMessage tone="info">
              No questions in this filter.
            </AlertMessage>
          ) : (
            filtered.map((question) => (
              <button
                key={question.question_id}
                type="button"
                aria-pressed={selectedQuestionId === question.question_id}
                onClick={() => selectQuestion(question)}
                className={`w-full rounded-lg border p-3 text-left ${
                  selectedQuestionId === question.question_id
                    ? "border-primary"
                    : "border-border"
                }`}
              >
                <p className="font-medium">{question.prompt}</p>
                <p className="text-xs text-muted-foreground">
                  {question.grading_status} · {question.awarded_marks ?? 0}/
                  {question.max_marks}
                </p>
              </button>
            ))
          )}
        </div>

        <div className="space-y-3 rounded-lg border p-4">
          {selected ? (
            <>
              <p className="font-medium">{selected.prompt}</p>
              <p className="text-sm text-muted-foreground">
                Maximum marks: {selected.max_marks}
              </p>
              <div className="rounded bg-muted p-3 text-sm whitespace-pre-wrap">
                {selected.student_answer_text || "No answer submitted."}
              </div>
              <label className="block text-sm font-medium" htmlFor="marks">
                Marks
              </label>
              <Input
                id="marks"
                type="number"
                min={0}
                max={selected.max_marks}
                value={marks}
                aria-invalid={validationError ? true : undefined}
                aria-describedby={validationError ? "marks-error" : undefined}
                onChange={(event) => {
                  setMarks(event.target.value);
                  setValidationError(null);
                }}
              />
              {validationError && (
                <p id="marks-error" className="text-sm text-danger" role="alert">
                  {validationError}
                </p>
              )}
              <label
                className="block text-sm font-medium"
                htmlFor="feedback"
              >
                Feedback
              </label>
              <Textarea
                id="feedback"
                value={feedback}
                onChange={(event) => setFeedback(event.target.value)}
              />
              <Button
                onClick={handleSaveClick}
                disabled={saveMutation.isPending}
              >
                Save grade
              </Button>
            </>
          ) : (
            <AlertMessage tone="info">
              Select a question to grade.
            </AlertMessage>
          )}
        </div>
      </div>

      <ConfirmDialog
        open={confirmOpen}
        onOpenChange={setConfirmOpen}
        title="Overwrite grade"
        description="This question already has a grade. Save the new marks?"
        confirmLabel="Save"
        loading={saveMutation.isPending}
        onConfirm={() => void save()}
      />
    </div>
  );
}