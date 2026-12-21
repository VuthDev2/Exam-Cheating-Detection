"use client";

import { useMemo, useState } from "react";
import { Controller, useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Search } from "lucide-react";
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
import { AlertMessage } from "@/components/feedback/alert-message";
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
  assignedStudentIds = [],
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  sessionId: string;
  assignedStudentIds?: string[];
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        {open && (
          <AddParticipantForm
            sessionId={sessionId}
            assignedStudentIds={assignedStudentIds}
            onDone={() => onOpenChange(false)}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}

function AddParticipantForm({
  sessionId,
  assignedStudentIds,
  onDone,
}: {
  sessionId: string;
  assignedStudentIds: string[];
  onDone: () => void;
}) {
  const queryClient = useQueryClient();
  const students = useActiveStudentOptions();
  const [formError, setFormError] = useState<string | null>(null);
  const [search, setSearch] = useState("");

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
  const options = useMemo(() => students.data ?? [], [students.data]);
  const assigned = useMemo(
    () => new Set(assignedStudentIds),
    [assignedStudentIds]
  );
  const eligible = useMemo(
    () => options.filter((student) => !assigned.has(student.id)),
    [options, assigned]
  );

  const selectedStudentId = useWatch({
    control: form.control,
    name: "student_id",
  });
  const normalizedSearch = search.trim().toLowerCase();
  const filtered = useMemo(() => {
    if (!normalizedSearch) return eligible;
    return eligible.filter((student) => {
      if (student.id === selectedStudentId) return true;
      return (
        student.full_name.toLowerCase().includes(normalizedSearch) ||
        student.email.toLowerCase().includes(normalizedSearch) ||
        student.id.toLowerCase().includes(normalizedSearch)
      );
    });
  }, [eligible, normalizedSearch, selectedStudentId]);

  const noEligibleStudents =
    !students.isLoading && !students.isError && eligible.length === 0;
  const noSearchMatches =
    !students.isLoading &&
    !students.isError &&
    eligible.length > 0 &&
    filtered.length === 0;

  return (
    <>
      <DialogHeader>
        <DialogTitle>Add participant</DialogTitle>
        <DialogDescription>
          Assign an active student account to this exam session. Only students
          not already assigned are listed.
        </DialogDescription>
      </DialogHeader>

      <form className="space-y-4" onSubmit={onSubmit} noValidate>
        <FormField
          id="participant-student-search"
          label="Find student"
          helper={`Search filters the active student records already loaded from the API.${
            options.length >= 200
              ? " The API caps this list at 200 active students."
              : ""
          }`}
        >
          <div className="relative">
            <Search
              aria-hidden="true"
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-secondary"
            />
            <Input
              id="participant-student-search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search loaded students by name, email, or ID"
              className="pl-9"
              aria-describedby="participant-student-search-helper"
              disabled={students.isLoading || noEligibleStudents}
            />
          </div>
        </FormField>

        <FormField
          id="participant-student"
          label="Student"
          required
          error={form.formState.errors.student_id?.message}
          helper={
            students.isLoading
              ? "Loading active student accounts…"
              : noEligibleStudents
                ? "All active student accounts returned by the API are already assigned to this session."
                : noSearchMatches
                  ? "No eligible students match your search."
                  : !students.isError && eligible.length > 0
                    ? `${eligible.length} eligible student${
                        eligible.length === 1 ? "" : "s"
                      } available.`
                    : undefined
          }
        >
          <Controller
            control={form.control}
            name="student_id"
            render={({ field }) => (
              <Select
                value={field.value || undefined}
                onValueChange={field.onChange}
                disabled={students.isLoading || noEligibleStudents}
              >
                <SelectTrigger
                  id="participant-student"
                  aria-invalid={Boolean(form.formState.errors.student_id)}
                  aria-required="true"
                  aria-describedby={
                    form.formState.errors.student_id
                      ? "participant-student-error"
                      : undefined
                  }
                >
                  <SelectValue
                    placeholder={
                      students.isLoading
                        ? "Loading active students…"
                        : noEligibleStudents
                          ? "No eligible students"
                          : "Select student"
                    }
                  />
                </SelectTrigger>
                <SelectContent>
                  {filtered.map((student) => (
                    <SelectItem key={student.id} value={student.id}>
                      {student.full_name} ({student.email})
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}
          />
        </FormField>

        {students.isError && (
          <AlertMessage tone="danger" role="alert">
            {getApiErrorMessage(students.error)}{" "}
            <button
              type="button"
              className="font-medium underline underline-offset-2"
              onClick={() => void students.refetch()}
            >
              Try again
            </button>
          </AlertMessage>
        )}

        {formError && (
          <AlertMessage tone="danger" role="alert">
            {formError}
          </AlertMessage>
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
          <Button type="submit" loading={pending}>
            Add participant
          </Button>
        </DialogFooter>
      </form>
    </>
  );
}
