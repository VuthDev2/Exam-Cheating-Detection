"use client";

import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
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
import { AlertMessage } from "@/components/feedback/alert-message";
import { FormErrorBox } from "@/components/feedback/error-state";
import { usersApi } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import {
  resetPasswordSchema,
  type ResetPasswordValues,
} from "@/features/users/schemas";
import type { User } from "@/types";

interface ResetPasswordDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  user: User;
}

export function ResetPasswordDialog({
  open,
  onOpenChange,
  user,
}: ResetPasswordDialogProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        {open && (
          <ResetPasswordForm
            key={user.id}
            user={user}
            onDone={() => onOpenChange(false)}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}

function ResetPasswordForm({
  user,
  onDone,
}: {
  user: User;
  onDone: () => void;
}) {
  const [formError, setFormError] = useState<string | null>(null);
  const form = useForm<ResetPasswordValues>({
    resolver: zodResolver(resetPasswordSchema),
    defaultValues: { password: "", confirmPassword: "" },
  });

  const mutation = useMutation({
    mutationFn: (values: ResetPasswordValues) =>
      usersApi.resetPassword(user.id, { password: values.password }),
  });

  const submit = form.handleSubmit(async (values) => {
    setFormError(null);
    try {
      await mutation.mutateAsync(values);
      toast.success(
        "Password reset. The user must sign in again with the new password."
      );
      onDone();
    } catch (error) {
      setFormError(getApiErrorMessage(error));
    }
  });

  const pending = mutation.isPending;

  return (
    <>
      <DialogHeader>
        <DialogTitle>Reset password</DialogTitle>
        <DialogDescription>
          Set a new password for {user.full_name} ({user.email}). Share it with
          the user directly.
        </DialogDescription>
      </DialogHeader>

      <form className="space-y-4" onSubmit={submit} noValidate>
        <AlertMessage tone="warning">
          All current sign-in sessions for this user end when you reset the
          password.
        </AlertMessage>

        <FormField
          id="reset-password"
          label="New password"
          required
          error={form.formState.errors.password?.message}
        >
          <Input
            id="reset-password"
            type="password"
            autoComplete="new-password"
            aria-invalid={Boolean(form.formState.errors.password)}
            aria-required="true"
            aria-describedby={
              form.formState.errors.password
                ? "reset-password-error"
                : undefined
            }
            disabled={pending}
            {...form.register("password")}
          />
        </FormField>

        <FormField
          id="reset-confirm-password"
          label="Confirm new password"
          required
          error={form.formState.errors.confirmPassword?.message}
        >
          <Input
            id="reset-confirm-password"
            type="password"
            autoComplete="new-password"
            aria-invalid={Boolean(form.formState.errors.confirmPassword)}
            aria-required="true"
            aria-describedby={
              form.formState.errors.confirmPassword
                ? "reset-confirm-password-error"
                : undefined
            }
            disabled={pending}
            {...form.register("confirmPassword")}
          />
        </FormField>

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
            Reset password
          </Button>
        </DialogFooter>
      </form>
    </>
  );
}
