"use client";

import { useState } from "react";
import { toast } from "sonner";
import { BookOpen, Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Badge } from "@/components/ui/badge";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { LoadingState } from "@/components/feedback/loading-state";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { getApiErrorMessage } from "@/lib/api/errors";
import type { QuestionBankItem, QuestionType } from "@/types";
import {
  useCreateQuestionBankItem,
  useDeleteQuestionBankItem,
  useQuestionBank,
} from "./queries";

const QUESTION_TYPES: { value: QuestionType; label: string }[] = [
  { value: "multiple_choice", label: "Multiple choice" },
  { value: "multiple_select", label: "Multiple select" },
  { value: "true_false", label: "True / False" },
  { value: "short_answer", label: "Short answer" },
  { value: "long_answer", label: "Long answer" },
];

function typeLabel(type: string) {
  return QUESTION_TYPES.find((item) => item.value === type)?.label ?? type;
}

function needsOptions(type: QuestionType) {
  return (
    type === "multiple_choice" ||
    type === "multiple_select" ||
    type === "true_false"
  );
}

interface OptionRow {
  text: string;
  is_correct: boolean;
}

/** Keep option rows valid for the selected question type. */
export function normalizeOptionsForType(
  type: QuestionType,
  options: OptionRow[]
): OptionRow[] {
  if (type === "true_false") {
    const two = [
      options[0] ?? { text: "", is_correct: false },
      options[1] ?? { text: "", is_correct: false },
    ];
    const correctIndex = Math.max(
      0,
      two.findIndex((option) => option.is_correct)
    );
    return two.map((option, index) => ({
      ...option,
      is_correct: index === correctIndex,
    }));
  }
  if (type === "multiple_choice") {
    const correctIndex = options.findIndex((option) => option.is_correct);
    return options.map((option, index) => ({
      ...option,
      is_correct: correctIndex === -1 ? index === 0 : index === correctIndex,
    }));
  }
  return options;
}

const emptyForm = {
  questionType: "multiple_choice" as QuestionType,
  prompt: "",
  marks: "1",
  options: [
    { text: "", is_correct: true },
    { text: "", is_correct: false },
  ] as OptionRow[],
  acceptedAnswers: "",
};

export function QuestionBankManagement() {
  const bankQuery = useQuestionBank();
  const createItem = useCreateQuestionBankItem();
  const deleteItem = useDeleteQuestionBankItem();

  const [dialogOpen, setDialogOpen] = useState(false);
  const [form, setForm] = useState(emptyForm);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);

  const items = bankQuery.data ?? [];

  const openCreate = () => {
    setForm(emptyForm);
    setDialogOpen(true);
  };

  const submit = async () => {
    const marks = Number(form.marks);
    if (!form.prompt.trim()) {
      toast.error("Enter a question prompt.");
      return;
    }
    if (!Number.isInteger(marks) || marks < 1) {
      toast.error("Marks must be a positive whole number.");
      return;
    }
    try {
      await createItem.mutateAsync({
        question_type: form.questionType,
        prompt: form.prompt.trim(),
        marks,
        options: needsOptions(form.questionType)
          ? form.options.map((option) => ({
              text: option.text.trim(),
              is_correct: option.is_correct,
            }))
          : [],
        accepted_text_answers:
          form.questionType === "short_answer"
            ? form.acceptedAnswers
                .split("\n")
                .map((answer) => answer.trim())
                .filter(Boolean)
            : [],
        requires_manual_grading: form.questionType === "long_answer",
      });
      toast.success("Question added to the bank.");
      setDialogOpen(false);
    } catch (error) {
      toast.error(getApiErrorMessage(error));
    }
  };

  const remove = async () => {
    if (!confirmDelete) return;
    try {
      await deleteItem.mutateAsync(confirmDelete);
      toast.success("Question removed from the bank.");
      setConfirmDelete(null);
    } catch (error) {
      toast.error(getApiErrorMessage(error));
    }
  };

  const setOptionCorrect = (index: number, checked: boolean) => {
    setForm((current) => ({
      ...current,
      options: current.options.map((option, optionIndex) => {
        if (current.questionType === "multiple_select") {
          return optionIndex === index
            ? { ...option, is_correct: checked }
            : option;
        }
        return optionIndex === index
          ? { ...option, is_correct: checked }
          : { ...option, is_correct: false };
      }),
    }));
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Question bank"
        description="Reusable questions that you can copy into any draft exam."
        actions={
          <Button onClick={openCreate}>
            <Plus className="mr-2 h-4 w-4" aria-hidden="true" />
            Add question
          </Button>
        }
      />

      <Card>
        <CardHeader>
          <CardTitle>Saved questions</CardTitle>
          <CardDescription>
            {items.length} question{items.length === 1 ? "" : "s"} in the bank.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {bankQuery.isLoading ? (
            <LoadingState label="Loading question bank…" />
          ) : bankQuery.isError ? (
            <ErrorState
              message={getApiErrorMessage(bankQuery.error)}
              onRetry={() => void bankQuery.refetch()}
            />
          ) : items.length === 0 ? (
            <EmptyState
              icon={BookOpen}
              title="No bank questions yet"
              description="Add a question, then reuse it in any draft exam."
            />
          ) : (
            <ul className="space-y-3">
              {items.map((item: QuestionBankItem) => (
                <li
                  key={item.id}
                  className="flex items-start justify-between gap-4 rounded-xl border border-border bg-background/50 p-4"
                >
                  <div className="min-w-0 space-y-1">
                    <p className="font-medium text-foreground">
                      {item.prompt}
                    </p>
                    <div className="flex flex-wrap items-center gap-2 text-xs text-secondary">
                      <Badge variant="neutral">
                        {typeLabel(item.question_type)}
                      </Badge>
                      <span>
                        {item.marks} mark{item.marks === 1 ? "" : "s"}
                      </span>
                    </div>
                    {item.options.length > 0 && (
                      <ul className="mt-2 space-y-1 text-xs text-secondary">
                        {item.options.map((option, index) => (
                          <li key={`${item.id}-${index}`}>
                            {option.text}
                            {option.is_correct ? " (correct)" : ""}
                          </li>
                        ))}
                      </ul>
                    )}
                    {item.accepted_text_answers.length > 0 && (
                      <p className="mt-2 text-xs text-secondary">
                        Accepted answers:{" "}
                        {item.accepted_text_answers.join(", ")}
                      </p>
                    )}
                  </div>
                  <Button
                    variant="ghost"
                    size="sm"
                    aria-label={`Delete question ${item.prompt}`}
                    onClick={() => setConfirmDelete(item.id)}
                  >
                    <Trash2 className="h-4 w-4" aria-hidden="true" />
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>Add bank question</DialogTitle>
          </DialogHeader>
          <div className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="bank-question-type">Question type</Label>
              <Select
                value={form.questionType}
                onValueChange={(value) =>
                  setForm((current) => {
                    const questionType = value as QuestionType;
                    return {
                      ...current,
                      questionType,
                      options: normalizeOptionsForType(
                        questionType,
                        current.options
                      ),
                    };
                  })
                }
              >
                <SelectTrigger id="bank-question-type">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {QUESTION_TYPES.map((type) => (
                    <SelectItem key={type.value} value={type.value}>
                      {type.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-2">
              <Label htmlFor="bank-prompt">Prompt</Label>
              <Textarea
                id="bank-prompt"
                rows={3}
                value={form.prompt}
                onChange={(event) =>
                  setForm((current) => ({
                    ...current,
                    prompt: event.target.value,
                  }))
                }
              />
            </div>

            <div className="space-y-2">
              <Label htmlFor="bank-marks">Marks</Label>
              <Input
                id="bank-marks"
                type="number"
                min={1}
                value={form.marks}
                onChange={(event) =>
                  setForm((current) => ({
                    ...current,
                    marks: event.target.value,
                  }))
                }
              />
            </div>

            {needsOptions(form.questionType) && (
              <div className="space-y-2">
                <Label>Options</Label>
                <p className="text-xs text-secondary">
                  Mark the correct option
                  {form.questionType === "multiple_select" ? "s" : ""}.
                </p>
                <div className="space-y-2">
                  {form.options.map((option, index) => (
                    <div key={index} className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        aria-label={`Option ${index + 1} is correct`}
                        checked={option.is_correct}
                        onChange={(event) =>
                          setOptionCorrect(index, event.target.checked)
                        }
                        className="h-4 w-4"
                      />
                      <Input
                        aria-label={`Option ${index + 1}`}
                        placeholder={`Option ${index + 1}`}
                        value={option.text}
                        onChange={(event) =>
                          setForm((current) => ({
                            ...current,
                            options: current.options.map((row, rowIndex) =>
                              rowIndex === index
                                ? { ...row, text: event.target.value }
                                : row
                            ),
                          }))
                        }
                      />
                      {form.options.length > 2 && (
                        <Button
                          variant="ghost"
                          size="sm"
                          aria-label={`Remove option ${index + 1}`}
                          onClick={() =>
                            setForm((current) => ({
                              ...current,
                              options: current.options.filter(
                                (_row, rowIndex) => rowIndex !== index
                              ),
                            }))
                          }
                        >
                          <Trash2 className="h-4 w-4" aria-hidden="true" />
                        </Button>
                      )}
                    </div>
                  ))}
                </div>
                {form.questionType !== "true_false" && (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() =>
                      setForm((current) => ({
                        ...current,
                        options: [
                          ...current.options,
                          { text: "", is_correct: false },
                        ],
                      }))
                    }
                  >
                    <Plus className="mr-1.5 h-4 w-4" aria-hidden="true" />
                    Add option
                  </Button>
                )}
              </div>
            )}

            {form.questionType === "short_answer" && (
              <div className="space-y-2">
                <Label htmlFor="bank-accepted">Accepted answers</Label>
                <p className="text-xs text-secondary">
                  One accepted answer per line. Case and extra spaces are
                  ignored when grading.
                </p>
                <Textarea
                  id="bank-accepted"
                  rows={3}
                  value={form.acceptedAnswers}
                  onChange={(event) =>
                    setForm((current) => ({
                      ...current,
                      acceptedAnswers: event.target.value,
                    }))
                  }
                />
              </div>
            )}
          </div>
          <DialogFooter>
            <Button
              variant="secondary"
              onClick={() => setDialogOpen(false)}
              disabled={createItem.isPending}
            >
              Cancel
            </Button>
            <Button onClick={() => void submit()} disabled={createItem.isPending}>
              {createItem.isPending ? "Saving…" : "Save question"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={confirmDelete !== null}
        onOpenChange={(open) => {
          if (!open) setConfirmDelete(null);
        }}
        title="Delete bank question"
        description="Delete this question from the bank? Exams that already copied it keep their own copy."
        confirmLabel="Delete"
        loading={deleteItem.isPending}
        onConfirm={() => void remove()}
      />
    </div>
  );
}
