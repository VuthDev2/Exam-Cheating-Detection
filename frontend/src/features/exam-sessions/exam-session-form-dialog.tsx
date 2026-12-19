"use client";

import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Loader2 } from "lucide-react";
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
import { Label, RequiredMark } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { FormError } from "@/components/feedback/error-state";
import {
  examSessionsApi,
  type ExamSessionCreateInput,
  type ExamSessionUpdateInput,
} from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import { fromDateTimeLocal, toDateTimeLocal } from "./datetime";
import { examSessionsQueryKeys, useExamOptions } from "./queries";
import {
  createExamSessionSchema,
  updateExamSessionSchema,
  type CreateExamSessionValues,
  type UpdateExamSessionValues,
} from "./schemas";
import type { ExamSession } from "@/types";

export function ExamSessionFormDialog({
  open,
  onOpenChange,
  session,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  session?: ExamSession;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-xl">
        {open && (
          <ExamSessionForm
            key={session?.id ?? "create"}
            session={session}
            onDone={() => onOpenChange(false)}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}

function ExamSessionForm({
  session,
  onDone,
}: {
  session?: ExamSession;
  onDone: () => void;
}) {
  const isEdit = Boolean(session);
  const queryClient = useQueryClient();
  const exams = useExamOptions();
  const [formError, setFormError] = useState<string | null>(null);

  const invalidate = () => {
    void queryClient.invalidateQueries({
      queryKey: examSessionsQueryKeys.all,
    });
    void queryClient.invalidateQueries({ queryKey: ["admin", "dashboard"] });
  };

  if (isEdit) {
    return (
      <EditSessionForm
        session={session!}
        onDone={onDone}
        invalidate={invalidate}
        setFormError={setFormError}
        formError={formError}
      />
    );
  }

  return (
    <CreateSessionForm
      exams={exams.data ?? []}
      examsLoading={exams.isLoading}
      onDone={onDone}
      invalidate={invalidate}
      setFormError={setFormError}
      formError={formError}
    />
  );
}

function CreateSessionForm({
  exams,
  examsLoading,
  onDone,
  invalidate,
  setFormError,
  formError,
}: {
  exams: { id: string; title: string; status: string }[];
  examsLoading: boolean;
  onDone: () => void;
  invalidate: () => void;
  setFormError: (value: string | null) => void;
  formError: string | null;
}) {
  const form = useForm<CreateExamSessionValues>({
    resolver: zodResolver(createExamSessionSchema),
    defaultValues: { exam_id: "", scheduled_start: "", scheduled_end: "" },
  });

  const mutation = useMutation({
    mutationFn: (payload: ExamSessionCreateInput) =>
      examSessionsApi.create(payload),
  });

  const onSubmit = form.handleSubmit(async (values) => {
    setFormError(null);
    const start = fromDateTimeLocal(values.scheduled_start);
    const end = fromDateTimeLocal(values.scheduled_end);
    if (!start || !end) {
      setFormError("Enter valid start and end times.");
      return;
    }
    try {
      await mutation.mutateAsync({
        exam_id: values.exam_id,
        scheduled_start: start,
        scheduled_end: end,
      });
      toast.success("Exam session created.");
      invalidate();
      onDone();
    } catch (error) {
      setFormError(getApiErrorMessage(error));
    }
  });

  const pending = mutation.isPending;

  return (
    <>
      <DialogHeader>
        <DialogTitle>Create exam session</DialogTitle>
        <DialogDescription>
          Schedule a session for an existing exam. New sessions start as
          scheduled.
        </DialogDescription>
      </DialogHeader>

      <form className="space-y-4" onSubmit={onSubmit} noValidate>
        <div className="space-y-1.5">
          <Label htmlFor="session-exam">
            Exam
            <RequiredMark />
          </Label>
          <Controller
            control={form.control}
            name="exam_id"
            render={({ field }) => (
              <Select
                value={field.value || undefined}
                onValueChange={field.onChange}
                disabled={examsLoading}
              >
                <SelectTrigger
                  id="session-exam"
                  aria-invalid={Boolean(form.formState.errors.exam_id)}
                  aria-required="true"
                  aria-describedby={
                    form.formState.errors.exam_id
                      ? "session-exam-error"
                      : undefined
                  }
                >
                  <SelectValue placeholder="Select exam" />
                </SelectTrigger>
                <SelectContent>
                  {exams.map((exam) => (
                    <SelectItem key={exam.id} value={exam.id}>
                      {exam.title}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}
          />
          {form.formState.errors.exam_id && (
            <FormError id="session-exam-error">
              {form.formState.errors.exam_id.message}
            </FormError>
          )}
          {!examsLoading && exams.length === 0 && (
            <p className="text-xs text-secondary">
              No exams available. Create an exam first.
            </p>
          )}
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor="session-start">
              Scheduled start
              <RequiredMark />
            </Label>
            <Input
              id="session-start"
              type="datetime-local"
              aria-invalid={Boolean(form.formState.errors.scheduled_start)}
              aria-required="true"
              aria-describedby={
                form.formState.errors.scheduled_start
                  ? "session-start-error"
                  : undefined
              }
              {...form.register("scheduled_start")}
            />
            {form.formState.errors.scheduled_start && (
              <FormError id="session-start-error">
                {form.formState.errors.scheduled_start.message}
              </FormError>
            )}
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="session-end">
              Scheduled end
              <RequiredMark />
            </Label>
            <Input
              id="session-end"
              type="datetime-local"
              aria-invalid={Boolean(form.formState.errors.scheduled_end)}
              aria-required="true"
              aria-describedby={
                form.formState.errors.scheduled_end
                  ? "session-end-error"
                  : undefined
              }
              {...form.register("scheduled_end")}
            />
            {form.formState.errors.scheduled_end && (
              <FormError id="session-end-error">
                {form.formState.errors.scheduled_end.message}
              </FormError>
            )}
          </div>
        </div>

        {formError && (
          <div
            role="alert"
            className="rounded-md border border-danger/20 bg-danger/5 px-3 py-2 text-sm text-danger"
          >
            {formError}
          </div>
        )}

        <DialogFooter>
          <Button
            type="button"
            variant="secondary"
            onClick={onDone}
            disabled={pending}
          >
            Cancel
          </Button>
          <Button type="submit" disabled={pending}>
            {pending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            Create session
          </Button>
        </DialogFooter>
      </form>
    </>
  );
}

function EditSessionForm({
  session,
  onDone,
  invalidate,
  setFormError,
  formError,
}: {
  session: ExamSession;
  onDone: () => void;
  invalidate: () => void;
  setFormError: (value: string | null) => void;
  formError: string | null;
}) {
  const form = useForm<UpdateExamSessionValues>({
    resolver: zodResolver(updateExamSessionSchema),
    defaultValues: {
      scheduled_start: toDateTimeLocal(session.scheduled_start),
      scheduled_end: toDateTimeLocal(session.scheduled_end),
    },
  });

  const mutation = useMutation({
    mutationFn: (payload: ExamSessionUpdateInput) =>
      examSessionsApi.update(session.id, payload),
  });

  const onSubmit = form.handleSubmit(async (values) => {
    setFormError(null);
    const start = fromDateTimeLocal(values.scheduled_start);
    const end = fromDateTimeLocal(values.scheduled_end);
    if (!start || !end) {
      setFormError("Enter valid start and end times.");
      return;
    }
    try {
      await mutation.mutateAsync({
        scheduled_start: start,
        scheduled_end: end,
      });
      toast.success("Exam session updated.");
      invalidate();
      onDone();
    } catch (error) {
      setFormError(getApiErrorMessage(error));
    }
  });

  const pending = mutation.isPending;

  return (
    <>
      <DialogHeader>
        <DialogTitle>Edit exam session</DialogTitle>
        <DialogDescription>
          Update the scheduled start and end times. Status changes use the
          session lifecycle actions.
        </DialogDescription>
      </DialogHeader>

      <form className="space-y-4" onSubmit={onSubmit} noValidate>
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor="edit-session-start">
              Scheduled start
              <RequiredMark />
            </Label>
            <Input
              id="edit-session-start"
              type="datetime-local"
              aria-invalid={Boolean(form.formState.errors.scheduled_start)}
              aria-required="true"
              aria-describedby={
                form.formState.errors.scheduled_start
                  ? "edit-session-start-error"
                  : undefined
              }
              {...form.register("scheduled_start")}
            />
            {form.formState.errors.scheduled_start && (
              <FormError id="edit-session-start-error">
                {form.formState.errors.scheduled_start.message}
              </FormError>
            )}
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="edit-session-end">
              Scheduled end
              <RequiredMark />
            </Label>
            <Input
              id="edit-session-end"
              type="datetime-local"
              aria-invalid={Boolean(form.formState.errors.scheduled_end)}
              aria-required="true"
              aria-describedby={
                form.formState.errors.scheduled_end
                  ? "edit-session-end-error"
                  : undefined
              }
              {...form.register("scheduled_end")}
            />
            {form.formState.errors.scheduled_end && (
              <FormError id="edit-session-end-error">
                {form.formState.errors.scheduled_end.message}
              </FormError>
            )}
          </div>
        </div>

        {formError && (
          <div
            role="alert"
            className="rounded-md border border-danger/20 bg-danger/5 px-3 py-2 text-sm text-danger"
          >
            {formError}
          </div>
        )}

        <DialogFooter>
          <Button
            type="button"
            variant="secondary"
            onClick={onDone}
            disabled={pending}
          >
            Cancel
          </Button>
          <Button type="submit" disabled={pending}>
            {pending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            Save changes
          </Button>
        </DialogFooter>
      </form>
    </>
  );
}
