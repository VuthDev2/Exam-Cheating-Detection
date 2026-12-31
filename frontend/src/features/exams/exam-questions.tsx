"use client";

/* eslint-disable react-hooks/set-state-in-effect */

import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import {
  ArrowDown,
  ArrowUp,
  BookOpen,
  GripVertical,
  Pencil,
  Plus,
  Trash2,
  Upload,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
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
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { LoadingState } from "@/components/feedback/loading-state";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { ApiError } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import type { Exam, ExamQuestion, ExamQuestionOption, QuestionType } from "@/types";
import { QuestionBankPicker } from "./question-bank-picker";
import {
  useCreateExamQuestion,
  useCreateExamQuestionCorrectAnswer,
  useCreateExamQuestionOption,
  useDeleteExamQuestion,
  useDeleteExamQuestionCorrectAnswer,
  useDeleteExamQuestionOption,
  useExamQuestionCorrectAnswer,
  useExamQuestions,
  useImportExamQuestions,
  useReorderExamQuestionOptions,
  useReorderExamQuestions,
  useUpdateExamQuestion,
  useUpdateExamQuestionCorrectAnswer,
  useUpdateExamQuestionOption,
} from "./question-queries";

const QUESTION_TYPES: { value: QuestionType; label: string }[] = [
  { value: "multiple_choice", label: "Multiple choice" },
  { value: "multiple_select", label: "Multiple select" },
  { value: "true_false", label: "True / False" },
  { value: "short_answer", label: "Short answer" },
  { value: "long_answer", label: "Long answer" },
];

function typeLabel(type: QuestionType) {
  return QUESTION_TYPES.find((item) => item.value === type)?.label ?? type;
}

function needsOptions(type: QuestionType) {
  return (
    type === "multiple_choice" ||
    type === "multiple_select" ||
    type === "true_false"
  );
}

interface QuestionFormState {
  questionType: QuestionType;
  prompt: string;
  marks: string;
  required: boolean;
}

const emptyQuestionForm: QuestionFormState = {
  questionType: "short_answer",
  prompt: "",
  marks: "1",
  required: true,
};

export function ExamQuestions({ exam }: { exam: Exam }) {
  const readonly = exam.status !== "draft";
  const questionsQuery = useExamQuestions(exam.id);
  const createQuestion = useCreateExamQuestion(exam.id);
  const updateQuestion = useUpdateExamQuestion(exam.id);
  const deleteQuestion = useDeleteExamQuestion(exam.id);
  const reorderQuestions = useReorderExamQuestions(exam.id);
  const importQuestions = useImportExamQuestions(exam.id);

  const [questionDialogOpen, setQuestionDialogOpen] = useState(false);
  const [editingQuestion, setEditingQuestion] =
    useState<ExamQuestion | null>(null);
  const [form, setForm] = useState<QuestionFormState>(emptyQuestionForm);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const [bankOpen, setBankOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [importContent, setImportContent] = useState("");
  const [importFileName, setImportFileName] = useState<string | null>(null);
  const [importErrors, setImportErrors] = useState<string[]>([]);

  const questions = Array.isArray(questionsQuery.data)
    ? questionsQuery.data
    : [];
  const activeEditingQuestion =
    editingQuestion === null
      ? null
      : (questions.find((item) => item.id === editingQuestion.id) ??
        editingQuestion);
  const totalMarks = questions.reduce(
    (sum, question) => sum + question.marks,
    0
  );

  const openCreate = () => {
    setEditingQuestion(null);
    setForm(emptyQuestionForm);
    setQuestionDialogOpen(true);
  };

  const openEdit = (question: ExamQuestion) => {
    setEditingQuestion(question);
    setForm({
      questionType: question.question_type,
      prompt: question.prompt,
      marks: String(question.marks),
      required: question.is_required,
    });
    setQuestionDialogOpen(true);
  };

  const closeDialog = () => {
    setQuestionDialogOpen(false);
    setEditingQuestion(null);
  };

  const submitQuestion = async () => {
    const marks = Number(form.marks);
    if (!form.prompt.trim()) {
      toast.error("Question prompt is required.");
      return;
    }
    if (!Number.isFinite(marks) || marks <= 0) {
      toast.error("Marks must be greater than 0.");
      return;
    }
    const payload = {
      question_type: form.questionType,
      prompt: form.prompt.trim(),
      marks,
      position: editingQuestion
        ? editingQuestion.position
        : questions.length + 1,
      is_required: form.required,
    };
    try {
      if (editingQuestion) {
        await updateQuestion.mutateAsync({
          questionId: editingQuestion.id,
          payload,
        });
        toast.success("Question updated.");
      } else {
        await createQuestion.mutateAsync(payload);
        toast.success("Question created.");
      }
      closeDialog();
    } catch (error) {
      toast.error(getApiErrorMessage(error));
    }
  };

  const moveQuestion = async (index: number, direction: -1 | 1) => {
    const target = index + direction;
    if (target < 0 || target >= questions.length) return;
    const next = [...questions];
    [next[index], next[target]] = [next[target], next[index]];
    try {
      await reorderQuestions.mutateAsync(next.map((item) => item.id));
    } catch (error) {
      toast.error(getApiErrorMessage(error));
    }
  };

  const handleDelete = async () => {
    if (!confirmDelete) return;
    try {
      await deleteQuestion.mutateAsync(confirmDelete);
      toast.success("Question deleted.");
    } catch (error) {
      toast.error(getApiErrorMessage(error));
    } finally {
      setConfirmDelete(null);
    }
  };

  const openImport = () => {
    setImportContent("");
    setImportFileName(null);
    setImportErrors([]);
    setImportOpen(true);
  };

  const closeImport = () => {
    if (importQuestions.isPending) return;
    setImportOpen(false);
  };

  const handleImportFile = async (file: File | null) => {
    if (!file) return;
    setImportErrors([]);
    if (file.size > 500_000) {
      setImportErrors(["File is too large. Use 500 KB or less."]);
      return;
    }
    try {
      const text = await file.text();
      setImportContent(text);
      setImportFileName(file.name);
    } catch {
      setImportErrors(["Could not read the file."]);
    }
  };

  const submitImport = async () => {
    setImportErrors([]);
    if (!importContent.trim()) {
      setImportErrors(["Choose a file or paste CSV or JSON content."]);
      return;
    }
    try {
      const result = await importQuestions.mutateAsync(importContent);
      toast.success(
        `${result.imported} question${result.imported === 1 ? "" : "s"} imported.`
      );
      setImportOpen(false);
    } catch (error) {
      const details = error instanceof ApiError ? error.details : null;
      if (Array.isArray(details) && details.length > 0) {
        setImportErrors(
          details.map((item) => {
            const detail = item as { row?: number; message?: string };
            const prefix = detail.row ? `Row ${detail.row}: ` : "";
            return `${prefix}${detail.message ?? "Invalid value."}`;
          })
        );
      } else {
        setImportErrors([getApiErrorMessage(error)]);
      }
      toast.error(getApiErrorMessage(error));
    }
  };

  const isBusy =
    createQuestion.isPending ||
    updateQuestion.isPending ||
    deleteQuestion.isPending ||
    reorderQuestions.isPending ||
    importQuestions.isPending;

  return (
    <Card>
      <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <CardTitle>Questions</CardTitle>
          <p className="mt-1 text-sm text-secondary">
            {questions.length} question
            {questions.length === 1 ? "" : "s"} · {totalMarks} total mark
            {totalMarks === 1 ? "" : "s"}
          </p>
        </div>
        {!readonly && (
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="secondary"
              onClick={() => setBankOpen(true)}
              disabled={isBusy}
            >
              <BookOpen className="mr-2 h-4 w-4" aria-hidden="true" />
              Add from bank
            </Button>
            <Button variant="secondary" onClick={openImport} disabled={isBusy}>
              <Upload className="mr-2 h-4 w-4" aria-hidden="true" />
              Upload questions
            </Button>
            <Button onClick={openCreate} disabled={isBusy}>
              <Plus className="mr-2 h-4 w-4" aria-hidden="true" />
              Add question
            </Button>
          </div>
        )}
      </CardHeader>
      <CardContent>
        {questionsQuery.isLoading ? (
          <LoadingState label="Loading questions…" />
        ) : questionsQuery.isError ? (
          <ErrorState
            message={getApiErrorMessage(questionsQuery.error)}
            onRetry={() => void questionsQuery.refetch()}
          />
        ) : questions.length === 0 ? (
          <EmptyState
            title="No questions yet"
            description={
              readonly
                ? "This exam has no questions."
                : "Add the first question to start building this exam."
            }
          />
        ) : (
          <ul className="space-y-3">
            {questions.map((question, index) => (
              <li key={question.id}>
                <QuestionRow
                  question={question}
                  index={index}
                  total={questions.length}
                  readonly={readonly}
                  busy={isBusy}
                  onEdit={() => openEdit(question)}
                  onDelete={() => setConfirmDelete(question.id)}
                  onMoveUp={() => void moveQuestion(index, -1)}
                  onMoveDown={() => void moveQuestion(index, 1)}
                />
              </li>
            ))}
          </ul>
        )}
      </CardContent>

      {bankOpen && (
        <QuestionBankPicker
          examId={exam.id}
          onClose={() => setBankOpen(false)}
        />
      )}

      <Dialog open={questionDialogOpen} onOpenChange={setQuestionDialogOpen}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>
              {editingQuestion ? "Edit question" : "Add question"}
            </DialogTitle>
          </DialogHeader>
          <div className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="question-type">Question type</Label>
              <Select
                value={form.questionType}
                onValueChange={(value) =>
                  setForm((current) => ({
                    ...current,
                    questionType: value as QuestionType,
                  }))
                }
                disabled={Boolean(editingQuestion)}
              >
                <SelectTrigger id="question-type">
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
              {editingQuestion && (
                <p className="text-xs text-secondary">
                  Question type cannot be changed after creation.
                </p>
              )}
            </div>
            <div className="space-y-2">
              <Label htmlFor="question-prompt">Prompt</Label>
              <Textarea
                id="question-prompt"
                value={form.prompt}
                onChange={(event) =>
                  setForm((current) => ({
                    ...current,
                    prompt: event.target.value,
                  }))
                }
                rows={4}
              />
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="question-marks">Marks</Label>
                <Input
                  id="question-marks"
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
              <div className="flex items-center gap-2 pt-7">
                <input
                  id="question-required"
                  type="checkbox"
                  checked={form.required}
                  onChange={(event) =>
                    setForm((current) => ({
                      ...current,
                      required: event.target.checked,
                    }))
                  }
                  className="h-4 w-4"
                />
                <Label htmlFor="question-required">Required</Label>
              </div>
            </div>
            {activeEditingQuestion && needsOptions(form.questionType) && (
              <OptionEditor
                examId={exam.id}
                question={activeEditingQuestion}
                readonly={readonly}
              />
            )}
            {activeEditingQuestion && (
              <CorrectAnswerEditor
                examId={exam.id}
                question={activeEditingQuestion}
                readonly={readonly}
              />
            )}
            {editingQuestion &&
              form.questionType === "long_answer" && (
                <p className="text-xs text-secondary">
                  Students will provide a written response.
                </p>
              )}
          </div>
          <DialogFooter>
            <Button variant="secondary" onClick={closeDialog}>
              Cancel
            </Button>
            <Button onClick={() => void submitQuestion()} disabled={isBusy}>
              {editingQuestion ? "Save changes" : "Create question"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog
        open={importOpen}
        onOpenChange={(open) => {
          if (open) {
            setImportOpen(true);
          } else {
            closeImport();
          }
        }}
      >
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>Upload questions</DialogTitle>
          </DialogHeader>
          <div className="space-y-4">
            <p className="text-sm text-secondary">
              Upload a CSV or JSON file. New questions are added after
              existing questions. If any row is invalid, no questions are
              added.
            </p>
            <div className="space-y-2">
              <Label htmlFor="question-import-file">File (CSV or JSON)</Label>
              <Input
                id="question-import-file"
                type="file"
                accept=".csv,.json,text/csv,application/json"
                disabled={importQuestions.isPending}
                onChange={(event) => {
                  const file = event.target.files?.[0] ?? null;
                  void handleImportFile(file);
                }}
              />
              {importFileName && (
                <p className="text-xs text-secondary">
                  Loaded: {importFileName}
                </p>
              )}
            </div>
            <div className="space-y-2">
              <Label htmlFor="question-import-content">
                Questions CSV or JSON
              </Label>
              <Textarea
                id="question-import-content"
                value={importContent}
                onChange={(event) => setImportContent(event.target.value)}
                rows={8}
                placeholder="Paste CSV or JSON here, or choose a file above."
                disabled={importQuestions.isPending}
              />
            </div>
            <div className="space-y-1 rounded-md border border-border p-3 text-xs text-secondary">
              <p className="font-medium text-foreground">CSV columns</p>
              <p>
                question_type, prompt, marks, is_required, options,
                correct_answers
              </p>
              <p>
                options and correct_answers use | between values. Correct
                option numbers start at 1. Short answers list accepted text.
                Long answers leave both empty.
              </p>
              <pre className="mt-2 whitespace-pre-wrap">
                {
                  "question_type,prompt,marks,is_required,options,correct_answers\n" +
                  "multiple_choice,What is 2 + 2?,1,true,3|4|5,2\n" +
                  "short_answer,Name the capital of France,2,true,,Paris\n" +
                  "long_answer,Explain your answer,5,true,,"
                }
              </pre>
            </div>
            {importErrors.length > 0 && (
              <ul
                role="alert"
                className="list-disc space-y-1 pl-5 text-sm text-danger"
              >
                {importErrors.map((message, index) => (
                  <li key={index}>{message}</li>
                ))}
              </ul>
            )}
          </div>
          <DialogFooter>
            <Button
              variant="secondary"
              onClick={closeImport}
              disabled={importQuestions.isPending}
            >
              Cancel
            </Button>
            <Button
              onClick={() => void submitImport()}
              disabled={importQuestions.isPending || !importContent.trim()}
            >
              {importQuestions.isPending ? "Importing…" : "Import questions"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={confirmDelete !== null}
        onOpenChange={(open) => {
          if (!open) setConfirmDelete(null);
        }}
        title="Delete question"
        description="Delete this question and its options?"
        confirmLabel="Delete"
        destructive
        loading={deleteQuestion.isPending}
        onConfirm={() => void handleDelete()}
      />
    </Card>
  );
}

function QuestionRow({
  question,
  index,
  total,
  readonly,
  busy,
  onEdit,
  onDelete,
  onMoveUp,
  onMoveDown,
}: {
  question: ExamQuestion;
  index: number;
  total: number;
  readonly: boolean;
  busy: boolean;
  onEdit: () => void;
  onDelete: () => void;
  onMoveUp: () => void;
  onMoveDown: () => void;
}) {
  return (
    <Card className="border-border/70">
      <CardContent className="flex flex-col gap-3 p-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-semibold text-foreground">
              Q{index + 1}.
            </span>
            <Badge variant="primary">{typeLabel(question.question_type)}</Badge>
            <Badge variant="neutral">{question.marks} marks</Badge>
            {!question.is_required && (
              <Badge variant="neutral">Optional</Badge>
            )}
          </div>
          <p className="mt-2 whitespace-pre-wrap text-sm text-foreground">
            {question.prompt}
          </p>
          {needsOptions(question.question_type) && (
            <ul className="mt-3 space-y-1 text-sm text-secondary">
              {question.options.map((option) => (
                <li key={option.id}>
                  {option.position}. {option.option_text}
                </li>
              ))}
            </ul>
          )}
          {question.question_type === "long_answer" && (
            <p className="mt-2 text-xs text-secondary">
              Students will provide a written response.
            </p>
          )}
        </div>
        {!readonly && (
          <div className="flex shrink-0 items-center gap-1">
            <Button
              variant="ghost"
              size="icon"
              onClick={onMoveUp}
              disabled={busy || index === 0}
              aria-label="Move question up"
            >
              <ArrowUp className="h-4 w-4" aria-hidden="true" />
            </Button>
            <Button
              variant="ghost"
              size="icon"
              onClick={onMoveDown}
              disabled={busy || index === total - 1}
              aria-label="Move question down"
            >
              <ArrowDown className="h-4 w-4" aria-hidden="true" />
            </Button>
            <Button
              variant="ghost"
              size="icon"
              onClick={onEdit}
              disabled={busy}
              aria-label="Edit question"
            >
              <Pencil className="h-4 w-4" aria-hidden="true" />
            </Button>
            <Button
              variant="ghost"
              size="icon"
              onClick={onDelete}
              disabled={busy}
              aria-label="Delete question"
            >
              <Trash2 className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function OptionEditor({
  examId,
  question,
  readonly,
}: {
  examId: string;
  question: ExamQuestion;
  readonly: boolean;
}) {
  const createOption = useCreateExamQuestionOption(examId);
  const updateOption = useUpdateExamQuestionOption(examId);
  const deleteOption = useDeleteExamQuestionOption(examId);
  const reorderOptions = useReorderExamQuestionOptions(examId);

  const [newOptionText, setNewOptionText] = useState("");
  const [editingOptionId, setEditingOptionId] = useState<string | null>(null);
  const [editingText, setEditingText] = useState("");
  const editInputRef = useRef<HTMLInputElement>(null);
  const editButtonRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const restoreFocusOptionId = useRef<string | null>(null);

  // Move focus into the inline option editor, and return it to the option's
  // Edit button when the editor closes.
  useEffect(() => {
    if (editingOptionId) {
      editInputRef.current?.focus();
      editInputRef.current?.select();
      return;
    }
    const target = restoreFocusOptionId.current;
    restoreFocusOptionId.current = null;
    if (target) {
      editButtonRefs.current[target]?.focus();
    }
  }, [editingOptionId]);

  const options = [...question.options].sort(
    (a, b) => a.position - b.position
  );

  const moveOption = async (index: number, direction: -1 | 1) => {
    const target = index + direction;
    if (target < 0 || target >= options.length) return;
    const next = [...options];
    [next[index], next[target]] = [next[target], next[index]];
    try {
      await reorderOptions.mutateAsync({
        questionId: question.id,
        optionIds: next.map((item) => item.id),
      });
    } catch (error) {
      toast.error(getApiErrorMessage(error));
    }
  };

  const addOption = async () => {
    if (!newOptionText.trim()) {
      toast.error("Option text is required.");
      return;
    }
    if (question.question_type === "true_false" && options.length >= 2) {
      toast.error("True/false questions require exactly two options.");
      return;
    }
    try {
      await createOption.mutateAsync({
        questionId: question.id,
        payload: {
          option_text: newOptionText.trim(),
          position:
            options.length === 0
              ? 1
              : Math.max(...options.map((item) => item.position)) + 1,
        },
      });
      setNewOptionText("");
      toast.success("Option added.");
    } catch (error) {
      toast.error(getApiErrorMessage(error));
    }
  };

  const saveOption = async (option: ExamQuestionOption) => {
    if (!editingText.trim()) {
      toast.error("Option text is required.");
      return;
    }
    try {
      await updateOption.mutateAsync({
        questionId: question.id,
        optionId: option.id,
        payload: { option_text: editingText.trim() },
      });
      restoreFocusOptionId.current = option.id;
      setEditingOptionId(null);
      toast.success("Option updated.");
    } catch (error) {
      toast.error(getApiErrorMessage(error));
    }
  };

  const removeOption = async (optionId: string) => {
    try {
      await deleteOption.mutateAsync({
        questionId: question.id,
        optionId,
      });
      toast.success("Option deleted.");
    } catch (error) {
      toast.error(getApiErrorMessage(error));
    }
  };

  const busy =
    createOption.isPending ||
    updateOption.isPending ||
    deleteOption.isPending ||
    reorderOptions.isPending;

  return (
    <div className="space-y-3 rounded-md border border-border p-3">
      <div className="flex items-center justify-between">
        <p className="text-sm font-medium">Options</p>
        <span className="text-xs text-secondary">
          {options.length} option{options.length === 1 ? "" : "s"}
        </span>
      </div>
      {options.length === 0 ? (
        <p className="text-xs text-secondary">No options yet.</p>
      ) : (
        <ul className="space-y-2">
          {options.map((option, index) => (
            <li
              key={option.id}
              className="flex items-center gap-2 rounded-md border border-border px-2 py-1.5"
            >
              {editingOptionId === option.id ? (
                <>
                  <Input
                    ref={editInputRef}
                    aria-label="Edit option text"
                    value={editingText}
                    onChange={(event) =>
                      setEditingText(event.target.value)
                    }
                    className="h-8"
                  />
                  <Button
                    size="sm"
                    onClick={() => void saveOption(option)}
                    disabled={busy}
                  >
                    Save
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => {
                      restoreFocusOptionId.current = option.id;
                      setEditingOptionId(null);
                    }}
                  >
                    Cancel
                  </Button>
                </>
              ) : (
                <>
                  <GripVertical
                    className="h-4 w-4 text-secondary"
                    aria-hidden="true"
                  />
                  <span className="flex-1 text-sm">
                    {option.position}. {option.option_text}
                  </span>
                  {!readonly && (
                    <div className="flex items-center gap-1">
                      <Button
                        variant="ghost"
                        size="icon"
                        onClick={() => void moveOption(index, -1)}
                        disabled={busy || index === 0}
                        aria-label="Move option up"
                      >
                        <ArrowUp className="h-3.5 w-3.5" aria-hidden="true" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        onClick={() => void moveOption(index, 1)}
                        disabled={busy || index === options.length - 1}
                        aria-label="Move option down"
                      >
                        <ArrowDown className="h-3.5 w-3.5" aria-hidden="true" />
                      </Button>
                      <Button
                        ref={(node) => {
                          editButtonRefs.current[option.id] = node;
                        }}
                        variant="ghost"
                        size="icon"
                        onClick={() => {
                          setEditingOptionId(option.id);
                          setEditingText(option.option_text);
                        }}
                        disabled={busy}
                        aria-label="Edit option"
                      >
                        <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        onClick={() => void removeOption(option.id)}
                        disabled={busy}
                        aria-label="Delete option"
                      >
                        <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      </Button>
                    </div>
                  )}
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      {!readonly && (
        <div className="flex gap-2">
          <Input
            aria-label="New option text"
            value={newOptionText}
            onChange={(event) => setNewOptionText(event.target.value)}
            placeholder="New option text"
            className="h-8"
          />
          <Button size="sm" onClick={() => void addOption()} disabled={busy}>
            <Plus className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
            Add
          </Button>
        </div>
      )}
      {question.question_type === "true_false" && options.length < 2 && (
        <p className="text-xs text-secondary">
          Add two options before saving this true/false question.
        </p>
      )}
    </div>
  );
}
function CorrectAnswerEditor({
  examId,
  question,
  readonly,
}: {
  examId: string;
  question: ExamQuestion;
  readonly: boolean;
}) {
  const query = useExamQuestionCorrectAnswer(examId, question.id);
  const createMutation = useCreateExamQuestionCorrectAnswer(examId);
  const updateMutation = useUpdateExamQuestionCorrectAnswer(examId);
  const deleteMutation = useDeleteExamQuestionCorrectAnswer(examId);

  const [selected, setSelected] = useState<string[]>([]);
  const [textAnswers, setTextAnswers] = useState("");
  const [manual, setManual] = useState(
    question.question_type === "long_answer"
  );

  useEffect(() => {
    if (query.data) {
      setSelected(query.data.correct_option_ids ?? []);
      setTextAnswers(
        (query.data.accepted_text_answers ?? []).join("\n")
      );
      setManual(query.data.requires_manual_grading);
    } else if (query.isError) {
      setSelected([]);
      setTextAnswers("");
      setManual(question.question_type === "long_answer");
    }
  }, [query.data, query.isError, question.question_type]);

  const isObjective =
    question.question_type === "multiple_choice" ||
    question.question_type === "multiple_select" ||
    question.question_type === "true_false";

  const save = async () => {
    if (readonly) return;
    let correctOptionIds: string[] | null = null;
    let acceptedTextAnswers: string[] | null = null;
    let requiresManual = manual;

    if (isObjective) {
      if (
        question.question_type === "multiple_choice" ||
        question.question_type === "true_false"
      ) {
        if (selected.length !== 1) {
          toast.error("Select exactly one correct option.");
          return;
        }
      } else if (selected.length < 1) {
        toast.error("Select at least one correct option.");
        return;
      }
      correctOptionIds = selected;
      requiresManual = false;
    } else if (question.question_type === "short_answer") {
      const lines = textAnswers
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean);
      if (lines.length === 0) {
        toast.error("Enter at least one accepted answer.");
        return;
      }
      acceptedTextAnswers = lines;
      requiresManual = false;
    } else {
      correctOptionIds = null;
      acceptedTextAnswers = null;
      requiresManual = true;
    }

    const payload = {
      correct_option_ids: correctOptionIds,
      accepted_text_answers: acceptedTextAnswers,
      requires_manual_grading: requiresManual,
    };

    const busy =
      createMutation.isPending || updateMutation.isPending;
    if (busy) return;

    try {
      if (query.data) {
        await updateMutation.mutateAsync({
          questionId: question.id,
          payload,
        });
      } else {
        await createMutation.mutateAsync({
          questionId: question.id,
          payload,
        });
      }
      toast.success("Correct answer saved.");
    } catch (error) {
      toast.error(getApiErrorMessage(error));
    }
  };

  const remove = async () => {
    try {
      await deleteMutation.mutateAsync(question.id);
      setSelected([]);
      setTextAnswers("");
      setManual(question.question_type === "long_answer");
      toast.success("Correct answer removed.");
    } catch (error) {
      toast.error(getApiErrorMessage(error));
    }
  };

  const busy =
    query.isLoading ||
    createMutation.isPending ||
    updateMutation.isPending ||
    deleteMutation.isPending;

  return (
    <div className="space-y-3 rounded-md border border-border p-3">
      <div className="flex items-center justify-between">
        <p className="text-sm font-medium">Correct answer</p>
        {query.data && !readonly && (
          <Button
            size="sm"
            variant="secondary"
            onClick={() => void remove()}
            disabled={busy}
          >
            Remove
          </Button>
        )}
      </div>

      {query.isLoading ? (
        <p className="text-xs text-secondary">Loading…</p>
      ) : question.question_type === "long_answer" ? (
        <p className="text-xs text-secondary">
          Long-answer questions require manual grading.
        </p>
      ) : isObjective ? (
        <ul className="space-y-2">
          {question.options.map((option) => (
            <li key={option.id}>
              <label className="flex items-center gap-2">
                <input
                  type={
                    question.question_type === "multiple_select"
                      ? "checkbox"
                      : "radio"
                  }
                  name={`correct-${question.id}`}
                  checked={selected.includes(option.id)}
                  disabled={readonly || busy}
                  onChange={(event) => {
                    if (question.question_type === "multiple_select") {
                      setSelected((current) =>
                        event.target.checked
                          ? [...current, option.id]
                          : current.filter((id) => id !== option.id)
                      );
                    } else {
                      setSelected([option.id]);
                    }
                  }}
                  className="h-4 w-4"
                />
                <span className="text-sm">
                  {option.position}. {option.option_text}
                </span>
              </label>
            </li>
          ))}
        </ul>
      ) : (
        <Textarea
          aria-label="Accepted answers, one per line"
          value={textAnswers}
          onChange={(event) => setTextAnswers(event.target.value)}
          placeholder="One accepted answer per line"
          rows={3}
          disabled={readonly || busy}
        />
      )}

      {!readonly && (
        <Button size="sm" onClick={() => void save()} disabled={busy}>
          Save correct answer
        </Button>
      )}
    </div>
  );
}