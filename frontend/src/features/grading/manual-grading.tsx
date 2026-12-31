"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { ArrowLeft, CheckCircle2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { StatusBadge } from "@/components/ui/status-badge";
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
    () =>
      (query.data?.questions ?? []).filter(
        (q) => q.question_type === "long_answer"
      ),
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
      <PageHeader
        back={
          <Button asChild variant="ghost" size="sm" className="-ml-2">
            <Link href="/admin/results">
              <ArrowLeft className="mr-1.5 h-4 w-4" aria-hidden="true" />
              Back to results
            </Link>
          </Button>
        }
        title="Manual grading"
        description="Award marks and feedback for open-ended responses."
        actions={
          <div className="flex items-center gap-3 rounded-lg border border-border bg-surface px-3.5 py-2 text-sm">
            <StatusBadge
              tone={summary.status === "graded" ? "success" : "warning"}
            >
              Status: {summary.status}
            </StatusBadge>
            <span className="font-semibold tabular-nums text-foreground">
              Total: {summary.total_awarded_marks} / {summary.total_max_marks}
            </span>
          </div>
        }
      />

      <div className="flex flex-wrap gap-2" role="group" aria-label="Filter questions">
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

      <div className="grid gap-5 lg:grid-cols-[0.9fr_1.1fr] lg:items-start">
        <Card>
          <CardHeader>
            <CardTitle>Questions</CardTitle>
            <CardDescription>
              Select a response to review and grade.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {filtered.length === 0 ? (
              <AlertMessage tone="info">
                No questions in this filter.
              </AlertMessage>
            ) : (
              filtered.map((question) => {
                const isSelected = selectedQuestionId === question.question_id;
                const graded = question.grading_status === "graded";
                return (
                  <button
                    key={question.question_id}
                    type="button"
                    aria-pressed={isSelected}
                    onClick={() => selectQuestion(question)}
                    className={`w-full rounded-xl border p-3.5 text-left transition-colors ${
                      isSelected
                        ? "border-primary bg-primary-soft/30 ring-1 ring-primary/20"
                        : "border-border bg-background/50 hover:border-border-strong hover:bg-accent/50"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <p className="font-medium text-foreground">
                        {question.prompt}
                      </p>
                      <StatusBadge tone={graded ? "success" : "neutral"}>
                        {question.awarded_marks ?? 0}/{question.max_marks}
                      </StatusBadge>
                    </div>
                    <p className="mt-1 text-xs text-secondary">
                      {question.grading_status}
                    </p>
                  </button>
                );
              })
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>
              {selected ? selected.prompt : "Grading panel"}
            </CardTitle>
            <CardDescription>
              {selected
                ? `Maximum marks: ${selected.max_marks}`
                : "Choose a question from the list on the left."}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {selected ? (
              <>
                <div className="space-y-1.5">
                  <p className="text-xs font-medium uppercase tracking-wider text-secondary">
                    Student response
                  </p>
                  <div className="rounded-lg border border-border bg-background/70 p-3.5 text-sm leading-6 text-foreground whitespace-pre-wrap">
                    {selected.student_answer_text || "No answer submitted."}
                  </div>
                </div>

                <div className="space-y-1.5">
                  <label
                    className="block text-sm font-medium text-foreground"
                    htmlFor="marks"
                  >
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
                </div>

                <div className="space-y-1.5">
                  <label
                    className="block text-sm font-medium text-foreground"
                    htmlFor="feedback"
                  >
                    Feedback
                  </label>
                  <Textarea
                    id="feedback"
                    value={feedback}
                    placeholder="Optional feedback for the student…"
                    onChange={(event) => setFeedback(event.target.value)}
                  />
                </div>

                <Button
                  onClick={handleSaveClick}
                  disabled={saveMutation.isPending}
                >
                  <CheckCircle2
                    className="mr-1.5 h-4 w-4"
                    aria-hidden="true"
                  />
                  Save grade
                </Button>
              </>
            ) : (
              <AlertMessage tone="info">
                Select a question to grade.
              </AlertMessage>
            )}
          </CardContent>
        </Card>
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
