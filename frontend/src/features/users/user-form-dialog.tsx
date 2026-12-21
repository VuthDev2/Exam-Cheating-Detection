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
import { FormField } from "@/components/ui/form-field";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { FormErrorBox } from "@/components/feedback/error-state";
import { usersApi } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import {
  USER_ROLES,
  USER_STATUSES,
  roleLabel,
  statusLabel,
} from "@/features/users/constants";
import { usersQueryKeys } from "@/features/users/queries";
import {
  createUserSchema,
  updateUserSchema,
  type CreateUserValues,
  type UpdateUserValues,
} from "@/features/users/schemas";
import type { User } from "@/types";

interface UserFormDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  user?: User;
}

export function UserFormDialog({
  open,
  onOpenChange,
  user,
}: UserFormDialogProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        {open && (
          <UserForm
            key={user?.id ?? "create"}
            user={user}
            onDone={() => onOpenChange(false)}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}

function UserForm({ user, onDone }: { user?: User; onDone: () => void }) {
  const isEdit = Boolean(user);
  const queryClient = useQueryClient();
  const [formError, setFormError] = useState<string | null>(null);

  const createForm = useForm<CreateUserValues>({
    resolver: zodResolver(createUserSchema),
    defaultValues: {
      email: "",
      full_name: "",
      password: "",
      role: "student",
    },
  });

  const updateForm = useForm<UpdateUserValues>({
    resolver: zodResolver(updateUserSchema),
    defaultValues: {
      full_name: user?.full_name ?? "",
      role: user?.role ?? "student",
      status: user?.status ?? "active",
    },
  });

  const createMutation = useMutation({
    mutationFn: (values: CreateUserValues) => usersApi.create(values),
  });

  const updateMutation = useMutation({
    mutationFn: (values: UpdateUserValues) =>
      usersApi.update(user!.id, values),
  });

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: usersQueryKeys.all });
    void queryClient.invalidateQueries({ queryKey: ["admin", "dashboard"] });
  };

  const submitCreate = createForm.handleSubmit(async (values) => {
    setFormError(null);
    try {
      await createMutation.mutateAsync(values);
      toast.success("User created.");
      invalidate();
      onDone();
    } catch (error) {
      setFormError(getApiErrorMessage(error));
    }
  });

  const submitUpdate = updateForm.handleSubmit(async (values) => {
    setFormError(null);
    try {
      await updateMutation.mutateAsync(values);
      toast.success("User updated.");
      invalidate();
      onDone();
    } catch (error) {
      setFormError(getApiErrorMessage(error));
    }
  });

  const pending = createMutation.isPending || updateMutation.isPending;

  return (
    <>
      <DialogHeader>
        <DialogTitle>{isEdit ? "Edit user" : "Create user"}</DialogTitle>
        <DialogDescription>
          {isEdit
            ? "Update the user's name, role, or account status."
            : "Create an account with an initial password and role."}
        </DialogDescription>
      </DialogHeader>

      {isEdit ? (
        <form className="space-y-4" onSubmit={submitUpdate} noValidate>
          <div className="rounded-md border border-border bg-background px-3 py-2 text-sm">
            <span className="text-secondary">Email: </span>
            <span className="text-foreground">{user?.email}</span>
          </div>

          <FormField
            id="edit-full-name"
            label="Full name"
            required
            error={updateForm.formState.errors.full_name?.message}
          >
            <Input
              id="edit-full-name"
              aria-invalid={Boolean(updateForm.formState.errors.full_name)}
              aria-required="true"
              aria-describedby={
                updateForm.formState.errors.full_name
                  ? "edit-full-name-error"
                  : undefined
              }
              {...updateForm.register("full_name")}
            />
          </FormField>

          <div className="grid gap-4 sm:grid-cols-2">
            <FormField id="edit-role" label="Role">
              <Controller
                control={updateForm.control}
                name="role"
                render={({ field }) => (
                  <Select value={field.value} onValueChange={field.onChange}>
                    <SelectTrigger id="edit-role">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {USER_ROLES.map((role) => (
                        <SelectItem key={role} value={role}>
                          {roleLabel(role)}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              />
            </FormField>

            <FormField id="edit-status" label="Status">
              <Controller
                control={updateForm.control}
                name="status"
                render={({ field }) => (
                  <Select value={field.value} onValueChange={field.onChange}>
                    <SelectTrigger id="edit-status">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {USER_STATUSES.map((status) => (
                        <SelectItem key={status} value={status}>
                          {statusLabel(status)}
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
              Save changes
            </Button>
          </DialogFooter>
        </form>
      ) : (
        <form className="space-y-4" onSubmit={submitCreate} noValidate>
          <FormField
            id="create-email"
            label="Email"
            required
            error={createForm.formState.errors.email?.message}
          >
            <Input
              id="create-email"
              type="email"
              aria-invalid={Boolean(createForm.formState.errors.email)}
              aria-required="true"
              aria-describedby={
                createForm.formState.errors.email
                  ? "create-email-error"
                  : undefined
              }
              {...createForm.register("email")}
            />
          </FormField>

          <FormField
            id="create-full-name"
            label="Full name"
            required
            error={createForm.formState.errors.full_name?.message}
          >
            <Input
              id="create-full-name"
              aria-invalid={Boolean(createForm.formState.errors.full_name)}
              aria-required="true"
              aria-describedby={
                createForm.formState.errors.full_name
                  ? "create-full-name-error"
                  : undefined
              }
              {...createForm.register("full_name")}
            />
          </FormField>

          <FormField
            id="create-password"
            label="Password"
            required
            error={createForm.formState.errors.password?.message}
          >
            <Input
              id="create-password"
              type="password"
              autoComplete="new-password"
              aria-invalid={Boolean(createForm.formState.errors.password)}
              aria-required="true"
              aria-describedby={
                createForm.formState.errors.password
                  ? "create-password-error"
                  : undefined
              }
              {...createForm.register("password")}
            />
          </FormField>

          <FormField id="create-role" label="Role" required>
            <Controller
              control={createForm.control}
              name="role"
              render={({ field }) => (
                <Select value={field.value} onValueChange={field.onChange}>
                  <SelectTrigger id="create-role">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {USER_ROLES.map((role) => (
                      <SelectItem key={role} value={role}>
                        {roleLabel(role)}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              )}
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
              Create user
            </Button>
          </DialogFooter>
        </form>
      )}
    </>
  );
}
