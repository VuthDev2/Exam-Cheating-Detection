"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ArrowLeft, KeyRound, Pencil, Trash2, UserCheck, UserX } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { DetailItem, DetailList } from "@/components/ui/detail-list";
import { StatusBadge } from "@/components/ui/status-badge";
import { PageHeader } from "@/components/ui/page-header";
import { AlertMessage } from "@/components/feedback/alert-message";
import { DangerZone } from "@/components/feedback/danger-zone";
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
import { ResetPasswordDialog } from "@/features/users/reset-password-dialog";
import { UserFormDialog } from "@/features/users/user-form-dialog";

interface UserDetailProps {
  userId: string;
}

export function UserDetail({ userId }: UserDetailProps) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const query = useUser(userId);
  const [editOpen, setEditOpen] = useState(false);
  const [resetOpen, setResetOpen] = useState(false);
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
    <Button asChild variant="ghost" size="sm" className="-ml-2">
      <Link href="/admin/users">
        <ArrowLeft className="mr-1.5 h-4 w-4" aria-hidden="true" />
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
      <PageHeader
        back={backButton}
        title={user.full_name}
        description={user.email}
        actions={
          <>
            <Button variant="secondary" onClick={() => setEditOpen(true)}>
              <Pencil className="mr-2 h-4 w-4" aria-hidden="true" />
              Edit
            </Button>
            <Button variant="secondary" onClick={() => setResetOpen(true)}>
              <KeyRound className="mr-2 h-4 w-4" aria-hidden="true" />
              Reset password
            </Button>
            <Button
              variant="secondary"
              onClick={() => setStatusConfirmOpen(true)}
              disabled={pending}
            >
              {isActive ? (
                <UserX className="mr-2 h-4 w-4" aria-hidden="true" />
              ) : (
                <UserCheck className="mr-2 h-4 w-4" aria-hidden="true" />
              )}
              {isActive ? "Deactivate" : "Activate"}
            </Button>
          </>
        }
      />

      {actionError && (
        <AlertMessage tone="danger" role="alert">
          {actionError}
        </AlertMessage>
      )}

      <div className="grid gap-5 xl:grid-cols-[1.2fr_0.8fr]">
        <Card>
          <CardHeader>
            <CardTitle>Account details</CardTitle>
            <CardDescription>
              Identity, access role, and account metadata.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <DetailList>
              <DetailItem label="Email">{user.email}</DetailItem>
              <DetailItem label="Role">
                <StatusBadge
                  tone={ROLE_BADGE_VARIANT[user.role] ?? "neutral"}
                  dot={false}
                >
                  {roleLabel(user.role)}
                </StatusBadge>
              </DetailItem>
              <DetailItem label="Account status">
                <StatusBadge
                  tone={STATUS_BADGE_VARIANT[user.status] ?? "neutral"}
                >
                  {statusLabel(user.status)}
                </StatusBadge>
              </DetailItem>
              <DetailItem label="User ID" mono>
                {user.id}
              </DetailItem>
              <DetailItem label="Created">
                {formatDateTime(user.created_at)}
              </DetailItem>
              <DetailItem label="Last updated">
                {formatDateTime(user.updated_at)}
              </DetailItem>
            </DetailList>
          </CardContent>
        </Card>

        <Card className="h-fit">
          <CardHeader>
            <CardTitle>Account access</CardTitle>
            <CardDescription>Current sign-in state.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <AlertMessage tone={isActive ? "success" : "warning"}>
              {isActive
                ? "This account is active and can sign in with its assigned role."
                : "This account is disabled. The user cannot sign in until an administrator activates it."}
            </AlertMessage>
            <p className="text-xs leading-5 text-secondary">
              Name, role, and status are the supported fields on this screen.
              Email changes are not available. Use Reset password to give the
              user a new password.
            </p>
          </CardContent>
        </Card>
      </div>

      <DangerZone
        description="Delete this account. If existing records reference the account, the backend disables it instead of deleting it."
        action={
          <Button
            variant="destructive"
            onClick={() => setDeleteConfirmOpen(true)}
            disabled={pending}
          >
            <Trash2 className="mr-2 h-4 w-4" aria-hidden="true" />
            Delete
          </Button>
        }
      />

      <UserFormDialog
        open={editOpen}
        onOpenChange={setEditOpen}
        user={user}
      />

      <ResetPasswordDialog
        open={resetOpen}
        onOpenChange={setResetOpen}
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
