"use client";

import { useState } from "react";
import Link from "next/link";
import { Controller, useForm, useWatch } from "react-hook-form";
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
    defaultValues: {
      exam_id: "",
      scheduled_start: "",
      scheduled_end: "",
      allow_link_join: false,
      join_code: "",
    },
  });

  const allowLinkJoin = useWatch({
    control: form.control,
    name: "allow_link_join",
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
        ...(values.allow_link_join
          ? {
              allow_link_join: true,
              ...(values.join_code?.trim()
                ? { join_code: values.join_code.trim() }
                : {}),
            }
          : {}),
      });
      toast.success("Exam session created.");
      invalidate();
      onDone();
    } catch (error) {
      setFormError(getApiErrorMessage(error));
    }
  });

  const pending = mutation.isPending;
  const publishedExams = exams.filter(
    (exam) => exam.status === "published"
  );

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
        <FormField
          id="session-exam"
          label="Exam"
          required
          error={form.formState.errors.exam_id?.message}
          helper={
            !examsLoading && publishedExams.length === 0
              ? "No published exams are available. Publish an exam before scheduling a session. Go to exams to publish a draft."
              : undefined
          }
        >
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
                      : !examsLoading && publishedExams.length === 0
                        ? "session-exam-helper"
                        : undefined
                  }
                >
                  <SelectValue placeholder="Select exam" />
                </SelectTrigger>
                <SelectContent>
                  {publishedExams.map((exam) => (
                    <SelectItem key={exam.id} value={exam.id}>
                      {exam.title}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}
          />
        </FormField>

        {!examsLoading && publishedExams.length === 0 && (
          <p className="text-xs text-secondary">
            <Link
              href="/admin/exams"
              className="font-medium text-primary underline-offset-4 hover:underline"
            >
              Open exams to publish a draft
            </Link>
          </p>
        )}

        <div className="grid gap-4 sm:grid-cols-2">
          <FormField
            id="session-start"
            label="Scheduled start"
            required
            error={form.formState.errors.scheduled_start?.message}
          >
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
          </FormField>
          <FormField
            id="session-end"
            label="Scheduled end"
            required
            error={form.formState.errors.scheduled_end?.message}
          >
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
          </FormField>
        </div>

        <div className="space-y-3 rounded-lg border border-border bg-surface-subtle p-3.5">
          <label className="flex items-start gap-2.5 text-sm text-foreground">
            <input
              type="checkbox"
              className="mt-1 h-4 w-4 rounded border-border accent-primary"
              {...form.register("allow_link_join")}
            />
            <span>
              <span className="font-medium">
                Allow students to join via shared exam link
              </span>
              <span className="block text-xs text-secondary">
                Students who open the exam link are enrolled automatically when
                they join.
              </span>
            </span>
          </label>
          {allowLinkJoin && (
            <FormField
              id="session-join-code"
              label="Class join code (optional)"
              helper="Leave blank for open link join, or set a short code like CS101."
            >
              <Input
                id="session-join-code"
                type="text"
                placeholder="e.g. CS101-MIDTERM"
                {...form.register("join_code")}
              />
            </FormField>
          )}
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
          <FormField
            id="edit-session-start"
            label="Scheduled start"
            required
            error={form.formState.errors.scheduled_start?.message}
          >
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
          </FormField>
          <FormField
            id="edit-session-end"
            label="Scheduled end"
            required
            error={form.formState.errors.scheduled_end?.message}
          >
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
            Save changes
          </Button>
        </DialogFooter>
      </form>
    </>
  );
}
