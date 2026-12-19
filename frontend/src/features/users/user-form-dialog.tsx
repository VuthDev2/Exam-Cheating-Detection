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

          <div className="space-y-1.5">
            <Label htmlFor="edit-full-name">
              Full name
              <RequiredMark />
            </Label>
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
            {updateForm.formState.errors.full_name && (
              <FormError id="edit-full-name-error">
                {updateForm.formState.errors.full_name.message}
              </FormError>
            )}
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="edit-role">Role</Label>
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
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="edit-status">Status</Label>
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
      ) : (
        <form className="space-y-4" onSubmit={submitCreate} noValidate>
          <div className="space-y-1.5">
            <Label htmlFor="create-email">
              Email
              <RequiredMark />
            </Label>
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
            {createForm.formState.errors.email && (
              <FormError id="create-email-error">
                {createForm.formState.errors.email.message}
              </FormError>
            )}
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="create-full-name">
              Full name
              <RequiredMark />
            </Label>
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
            {createForm.formState.errors.full_name && (
              <FormError id="create-full-name-error">
                {createForm.formState.errors.full_name.message}
              </FormError>
            )}
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="create-password">
              Password
              <RequiredMark />
            </Label>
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
            {createForm.formState.errors.password && (
              <FormError id="create-password-error">
                {createForm.formState.errors.password.message}
              </FormError>
            )}
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="create-role">
              Role
              <RequiredMark />
            </Label>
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
              Create user
            </Button>
          </DialogFooter>
        </form>
      )}
    </>
  );
}
