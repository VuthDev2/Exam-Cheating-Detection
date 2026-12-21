"use client";

import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { FormField } from "@/components/ui/form-field";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { FormErrorBox } from "@/components/feedback/error-state";
import {
  examsApi,
  type ExamCreateInput,
  type ExamUpdateInput,
} from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import {
  EXAM_STATUSES,
  allowedExamStatuses,
  examStatusLabel,
} from "@/features/exams/constants";
import { fromDateTimeLocal, toDateTimeLocal } from "@/features/exams/datetime";
import { examsQueryKeys } from "@/features/exams/queries";
import { examSessionsQueryKeys } from "@/features/exam-sessions/queries";
import {
  examFormSchema,
  type ExamFormValues,
} from "@/features/exams/schemas";
import type { Exam } from "@/types";

interface ExamFormDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  exam?: Exam;
}

export function ExamFormDialog({
  open,
  onOpenChange,
  exam,
}: ExamFormDialogProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-xl">
        {open && (
          <ExamForm
            key={exam?.id ?? "create"}
            exam={exam}
            onDone={() => onOpenChange(false)}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}

function ExamForm({ exam, onDone }: { exam?: Exam; onDone: () => void }) {
  const isEdit = Boolean(exam);
  const queryClient = useQueryClient();
  const [formError, setFormError] = useState<string | null>(null);

  const form = useForm<ExamFormValues>({
    resolver: zodResolver(examFormSchema),
    defaultValues: {
      title: exam?.title ?? "",
      description: exam?.description ?? "",
      scheduled_start: toDateTimeLocal(exam?.scheduled_start),
      scheduled_end: toDateTimeLocal(exam?.scheduled_end),
      duration_minutes: exam?.duration_minutes ?? 60,
      status: exam?.status ?? "draft",
    },
  });

  const createMutation = useMutation({
    mutationFn: (payload: ExamCreateInput) => examsApi.create(payload),
  });
  const updateMutation = useMutation({
    mutationFn: (payload: ExamUpdateInput) =>
      examsApi.update(exam!.id, payload),
  });

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: examsQueryKeys.all });
    void queryClient.invalidateQueries({ queryKey: examSessionsQueryKeys.examOptions });
    void queryClient.invalidateQueries({ queryKey: ["admin", "dashboard"] });
  };

  const onSubmit = form.handleSubmit(async (values) => {
    setFormError(null);
    const description = values.description.trim()
      ? values.description
      : null;
    const payload: ExamCreateInput = {
      title: values.title,
      description,
      scheduled_start: fromDateTimeLocal(values.scheduled_start),
      scheduled_end: fromDateTimeLocal(values.scheduled_end),
      duration_minutes: values.duration_minutes,
      status: values.status,
    };

    try {
      if (isEdit) {
        await updateMutation.mutateAsync(payload);
        toast.success("Exam updated.");
      } else {
        await createMutation.mutateAsync(payload);
        toast.success("Exam created.");
      }
      invalidate();
      onDone();
    } catch (error) {
      setFormError(getApiErrorMessage(error));
    }
  });

  const pending = createMutation.isPending || updateMutation.isPending;
  const statusOptions = isEdit
    ? allowedExamStatuses(exam!.status)
    : EXAM_STATUSES;

  return (
    <>
      <DialogHeader>
        <DialogTitle>{isEdit ? "Edit exam" : "Create exam"}</DialogTitle>
        <DialogDescription>
          {isEdit
            ? "Update exam details and available status changes."
            : "Define the exam title, schedule, duration, and initial status."}
        </DialogDescription>
      </DialogHeader>

      <form className="space-y-4" onSubmit={onSubmit} noValidate>
        <FormField
          id="exam-title"
          label="Title"
          required
          error={form.formState.errors.title?.message}
        >
          <Input
            id="exam-title"
            aria-invalid={Boolean(form.formState.errors.title)}
            aria-required="true"
            aria-describedby={
              form.formState.errors.title ? "exam-title-error" : undefined
            }
            {...form.register("title")}
          />
        </FormField>

        <FormField id="exam-description" label="Description">
          <Textarea
            id="exam-description"
            {...form.register("description")}
          />
        </FormField>

        <div className="grid gap-4 sm:grid-cols-2">
          <FormField
            id="exam-start"
            label="Scheduled start"
            error={form.formState.errors.scheduled_start?.message}
          >
            <Input
              id="exam-start"
              type="datetime-local"
              aria-invalid={Boolean(form.formState.errors.scheduled_start)}
              aria-describedby={
                form.formState.errors.scheduled_start
                  ? "exam-start-error"
                  : undefined
              }
              {...form.register("scheduled_start")}
            />
          </FormField>

          <FormField
            id="exam-end"
            label="Scheduled end"
            error={form.formState.errors.scheduled_end?.message}
          >
            <Input
              id="exam-end"
              type="datetime-local"
              aria-invalid={Boolean(form.formState.errors.scheduled_end)}
              aria-describedby={
                form.formState.errors.scheduled_end
                  ? "exam-end-error"
                  : undefined
              }
              {...form.register("scheduled_end")}
            />
          </FormField>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <FormField
            id="exam-duration"
            label="Duration (minutes)"
            required
            error={form.formState.errors.duration_minutes?.message}
          >
            <Input
              id="exam-duration"
              type="number"
              min={1}
              aria-invalid={Boolean(form.formState.errors.duration_minutes)}
              aria-required="true"
              aria-describedby={
                form.formState.errors.duration_minutes
                  ? "exam-duration-error"
                  : undefined
              }
              {...form.register("duration_minutes", { valueAsNumber: true })}
            />
          </FormField>

          <FormField
            id="exam-status"
            label="Status"
            helper={
              isEdit
                ? "Status changes follow backend transition rules. Archived exams cannot be moved to another status."
                : undefined
            }
          >
            <Controller
              control={form.control}
              name="status"
              render={({ field }) => (
                <Select value={field.value} onValueChange={field.onChange}>
                  <SelectTrigger id="exam-status">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {statusOptions.map((status) => (
                      <SelectItem key={status} value={status}>
                        {examStatusLabel(status)}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              )}
            />
          </FormField>
        </div>

        {formError && <FormErrorBox>{formError}</FormErrorBox>}

        <DialogFooter>
          <Button
            type="button"
            variant="secondary"
            onClick={onDone}
            disabled={pending}
          >
            Cancel
          </Button>
          <Button type="submit" loading={pending}>
            {isEdit ? "Save changes" : "Create exam"}
          </Button>
        </DialogFooter>
      </form>
    </>
  );
}
