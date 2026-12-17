"use client";

import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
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
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { FormError } from "@/components/feedback/error-state";
import { participantsApi } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import {
  participantsQueryKeys,
  useActiveStudentOptions,
} from "@/features/participants/queries";

const schema = z.object({
  student_id: z.string().min(1, "Student is required."),
});

type Values = z.infer<typeof schema>;

export function AddParticipantDialog({
  open,
  onOpenChange,
  sessionId,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  sessionId: string;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        {open && (
          <AddParticipantForm
            sessionId={sessionId}
            onDone={() => onOpenChange(false)}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}

function AddParticipantForm({
  sessionId,
  onDone,
}: {
  sessionId: string;
  onDone: () => void;
}) {
  const queryClient = useQueryClient();
  const students = useActiveStudentOptions();
  const [formError, setFormError] = useState<string | null>(null);

  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { student_id: "" },
  });

  const mutation = useMutation({
    mutationFn: (studentId: string) =>
      participantsApi.create(sessionId, studentId),
  });

  const onSubmit = form.handleSubmit(async (values) => {
    setFormError(null);
    try {
      await mutation.mutateAsync(values.student_id);
      toast.success("Participant added.");
      void queryClient.invalidateQueries({
        queryKey: participantsQueryKeys.list(sessionId),
      });
      onDone();
    } catch (error) {
      setFormError(getApiErrorMessage(error));
    }
  });

  const pending = mutation.isPending;
  const options = students.data ?? [];

  return (
    <>
      <DialogHeader>
        <DialogTitle>Add participant</DialogTitle>
        <DialogDescription>
          Assign an active student account to this exam session.
        </DialogDescription>
      </DialogHeader>

      <form className="space-y-4" onSubmit={onSubmit} noValidate>
        <div className="space-y-1.5">
          <Label htmlFor="participant-student">Student</Label>
          <Controller
            control={form.control}
            name="student_id"
            render={({ field }) => (
              <Select
                value={field.value || undefined}
                onValueChange={field.onChange}
                disabled={students.isLoading}
              >
                <SelectTrigger id="participant-student">
                  <SelectValue placeholder="Select student" />
                </SelectTrigger>
                <SelectContent>
                  {options.map((student) => (
                    <SelectItem key={student.id} value={student.id}>
                      {student.full_name} ({student.email})
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}
          />
          {form.formState.errors.student_id && (
            <FormError>{form.formState.errors.student_id.message}</FormError>
          )}
          {!students.isLoading && options.length === 0 && (
            <p className="text-xs text-secondary">
              No active student accounts are available.
            </p>
          )}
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
            Add participant
          </Button>
        </DialogFooter>
      </form>
    </>
  );
}
