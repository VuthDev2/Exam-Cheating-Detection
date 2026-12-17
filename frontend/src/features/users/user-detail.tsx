"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ArrowLeft, Pencil, Trash2, UserCheck, UserX } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { LoadingState } from "@/components/feedback/loading-state";
import { ErrorState } from "@/components/feedback/error-state";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { usersApi, type UserUpdateInput } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime } from "@/lib/format";
import {
  ROLE_BADGE_VARIANT,
  STATUS_BADGE_VARIANT,
  roleLabel,
  statusLabel,
} from "@/features/users/constants";
import { usersQueryKeys, useUser } from "@/features/users/queries";
import { UserFormDialog } from "@/features/users/user-form-dialog";

interface UserDetailProps {
  userId: string;
}

export function UserDetail({ userId }: UserDetailProps) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const query = useUser(userId);
  const [editOpen, setEditOpen] = useState(false);
  const [statusConfirmOpen, setStatusConfirmOpen] = useState(false);
  const [deleteConfirmOpen, setDeleteConfirmOpen] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: usersQueryKeys.all });
    void queryClient.invalidateQueries({ queryKey: ["admin", "dashboard"] });
  };

  const statusMutation = useMutation({
    mutationFn: (payload: UserUpdateInput) =>
      usersApi.update(userId, payload),
  });

  const deleteMutation = useMutation({
    mutationFn: () => usersApi.remove(userId),
  });

  const handleStatusChange = async () => {
    if (!query.data) return;
    setActionError(null);
    const nextStatus =
      query.data.status === "active" ? "disabled" : "active";
    try {
      await statusMutation.mutateAsync({ status: nextStatus });
      toast.success(
        nextStatus === "active" ? "User activated." : "User deactivated."
      );
      setStatusConfirmOpen(false);
      invalidate();
    } catch (error) {
      const message = getApiErrorMessage(error);
      setActionError(message);
      toast.error(message);
    }
  };

  const handleDelete = async () => {
    setActionError(null);
    try {
      await deleteMutation.mutateAsync();
      toast.success(
        "User removed. Accounts with history are disabled instead of deleted."
      );
      setDeleteConfirmOpen(false);
      invalidate();
      router.push("/admin/users");
    } catch (error) {
      const message = getApiErrorMessage(error);
      setActionError(message);
      toast.error(message);
    }
  };

  const backButton = (
    <Button asChild variant="secondary" size="sm">
      <Link href="/admin/users">
        <ArrowLeft className="mr-2 h-4 w-4" />
        Back to users
      </Link>
    </Button>
  );

  if (query.isLoading) {
    return (
      <div className="space-y-4">
        {backButton}
        <LoadingState label="Loading user…" />
      </div>
    );
  }

  if (query.isError || !query.data) {
    return (
      <div className="space-y-4">
        {backButton}
        <ErrorState
          message={
            query.isError
              ? getApiErrorMessage(query.error)
              : "User not found."
          }
          onRetry={() => void query.refetch()}
        />
      </div>
    );
  }

  const user = query.data;
  const isActive = user.status === "active";
  const pending = statusMutation.isPending || deleteMutation.isPending;

  return (
    <div className="space-y-6">
      <div>{backButton}</div>

      <PageHeader
        title={user.full_name}
        description={user.email}
        actions={
          <>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setEditOpen(true)}
            >
              <Pencil className="mr-2 h-4 w-4" />
              Edit
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setStatusConfirmOpen(true)}
              disabled={pending}
            >
              {isActive ? (
                <UserX className="mr-2 h-4 w-4" />
              ) : (
                <UserCheck className="mr-2 h-4 w-4" />
              )}
              {isActive ? "Deactivate" : "Activate"}
            </Button>
            <Button
              variant="danger"
              size="sm"
              onClick={() => setDeleteConfirmOpen(true)}
              disabled={pending}
            >
              <Trash2 className="mr-2 h-4 w-4" />
              Delete
            </Button>
          </>
        }
      />

      {actionError && (
        <div
          role="alert"
          className="rounded-md border border-danger/20 bg-danger/5 px-3 py-2 text-sm text-danger"
        >
          {actionError}
        </div>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Account details</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid gap-x-8 gap-y-5 sm:grid-cols-2">
            <div>
              <dt className="text-sm text-secondary">Email</dt>
              <dd className="mt-1 text-sm font-medium text-foreground">
                {user.email}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Role</dt>
              <dd className="mt-1">
                <Badge variant={ROLE_BADGE_VARIANT[user.role] ?? "default"}>
                  {roleLabel(user.role)}
                </Badge>
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Status</dt>
              <dd className="mt-1">
                <Badge
                  variant={STATUS_BADGE_VARIANT[user.status] ?? "default"}
                >
                  {statusLabel(user.status)}
                </Badge>
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">User ID</dt>
              <dd className="mt-1 break-all font-mono text-xs text-foreground">
                {user.id}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Created</dt>
              <dd className="mt-1 text-sm text-foreground">
                {formatDateTime(user.created_at)}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Last updated</dt>
              <dd className="mt-1 text-sm text-foreground">
                {formatDateTime(user.updated_at)}
              </dd>
            </div>
          </dl>
        </CardContent>
      </Card>

      <UserFormDialog
        open={editOpen}
        onOpenChange={setEditOpen}
        user={user}
      />

      <ConfirmDialog
        open={statusConfirmOpen}
        onOpenChange={setStatusConfirmOpen}
        title={isActive ? "Deactivate user" : "Activate user"}
        description={
          isActive
            ? `Deactivate ${user.full_name}? They will no longer be able to sign in.`
            : `Activate ${user.full_name}? They will be able to sign in again.`
        }
        confirmLabel={isActive ? "Deactivate" : "Activate"}
        destructive={isActive}
        loading={statusMutation.isPending}
        onConfirm={handleStatusChange}
      />

      <ConfirmDialog
        open={deleteConfirmOpen}
        onOpenChange={setDeleteConfirmOpen}
        title="Delete user"
        description={`Delete ${user.full_name}? If the account is referenced by existing records, the backend will disable it instead.`}
        confirmLabel="Delete"
        destructive
        loading={deleteMutation.isPending}
        onConfirm={handleDelete}
      />
    </div>
  );
}
