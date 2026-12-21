"use client";

import { useState } from "react";
import Link from "next/link";
import type { ColumnDef } from "@tanstack/react-table";
import { Plus, X } from "lucide-react";
import { DataTable } from "@/components/data-table/data-table";
import {
  FilterGroup,
  TableToolbar,
} from "@/components/data-table/table-toolbar";
import { StatusBadge } from "@/components/ui/status-badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDate } from "@/lib/format";
import {
  ROLE_BADGE_VARIANT,
  STATUS_BADGE_VARIANT,
  USER_ROLES,
  USER_STATUSES,
  roleLabel,
  statusLabel,
} from "@/features/users/constants";
import { useUsersList } from "@/features/users/queries";
import { UserFormDialog } from "@/features/users/user-form-dialog";
import type { Role, User, UserStatus } from "@/types";

const columns: ColumnDef<User>[] = [
  {
    accessorKey: "full_name",
    header: "User",
    cell: ({ row }) => (
      <div className="min-w-0">
        <Link
          href={`/admin/users/${row.original.id}`}
          className="block break-words font-medium text-foreground underline-offset-4 hover:text-primary hover:underline"
        >
          {row.original.full_name}
        </Link>
        <span className="mt-0.5 block break-all text-xs text-secondary">
          {row.original.email}
        </span>
      </div>
    ),
  },
  {
    accessorKey: "role",
    header: "Role",
    meta: { className: "hidden lg:table-cell" },
    cell: ({ row }) => (
      <StatusBadge
        tone={ROLE_BADGE_VARIANT[row.original.role] ?? "neutral"}
        dot={false}
      >
        {roleLabel(row.original.role)}
      </StatusBadge>
    ),
  },
  {
    accessorKey: "status",
    header: "Status",
    cell: ({ row }) => (
      <StatusBadge
        tone={STATUS_BADGE_VARIANT[row.original.status] ?? "neutral"}
      >
        {statusLabel(row.original.status)}
      </StatusBadge>
    ),
  },
  {
    accessorKey: "created_at",
    header: "Created",
    meta: { className: "hidden xl:table-cell" },
    cell: ({ row }) => (
      <span className="whitespace-nowrap text-secondary">
        {formatDate(row.original.created_at)}
      </span>
    ),
  },
  {
    id: "actions",
    header: "",
    meta: { className: "whitespace-nowrap text-right" },
    cell: ({ row }) => (
      <Button asChild variant="secondary" size="sm">
        <Link href={`/admin/users/${row.original.id}`}>View</Link>
      </Button>
    ),
  },
];

export function UsersManagement() {
  const [page, setPage] = useState(1);
  const [roleFilter, setRoleFilter] = useState<Role | undefined>();
  const [statusFilter, setStatusFilter] = useState<UserStatus | undefined>();
  const [createOpen, setCreateOpen] = useState(false);

  const query = useUsersList({
    page,
    role: roleFilter,
    status: statusFilter,
  });

  const hasNext = query.data?.hasNext ?? false;
  const pageCount = hasNext ? page + 1 : page;
  const filtered = Boolean(roleFilter || statusFilter);

  const clearFilters = () => {
    setRoleFilter(undefined);
    setStatusFilter(undefined);
    setPage(1);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Users"
        description="Manage administrator, supervisor, and student accounts."
        actions={
          <Button onClick={() => setCreateOpen(true)}>
            <Plus className="mr-2 h-4 w-4" aria-hidden="true" />
            Create user
          </Button>
        }
      />

      <Card>
        <div className="px-5 pt-5">
          <TableToolbar
            actions={
              filtered ? (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={clearFilters}
                  className="text-secondary"
                >
                  <X className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                  Clear filters
                </Button>
              ) : undefined
            }
          >
            <FilterGroup label="Role">
              <Select
                value={roleFilter ?? "all"}
                onValueChange={(value) => {
                  setRoleFilter(
                    value === "all" ? undefined : (value as Role)
                  );
                  setPage(1);
                }}
              >
                <SelectTrigger aria-label="Filter by role">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All roles</SelectItem>
                  {USER_ROLES.map((role) => (
                    <SelectItem key={role} value={role}>
                      {roleLabel(role)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </FilterGroup>

            <FilterGroup label="Account status">
              <Select
                value={statusFilter ?? "all"}
                onValueChange={(value) => {
                  setStatusFilter(
                    value === "all" ? undefined : (value as UserStatus)
                  );
                  setPage(1);
                }}
              >
                <SelectTrigger aria-label="Filter by status">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All statuses</SelectItem>
                  {USER_STATUSES.map((status) => (
                    <SelectItem key={status} value={status}>
                      {statusLabel(status)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </FilterGroup>
          </TableToolbar>
        </div>

        <DataTable
          columns={columns}
          data={query.data?.items ?? []}
          loading={query.isLoading}
          error={query.isError ? getApiErrorMessage(query.error) : null}
          onRetry={() => void query.refetch()}
          emptyTitle="No users found"
          emptyDescription={
            filtered
              ? "No users match the selected filters."
              : "Create a user to get started."
          }
          page={page}
          pageCount={pageCount}
          onPageChange={setPage}
        />
      </Card>

      <UserFormDialog open={createOpen} onOpenChange={setCreateOpen} />
    </div>
  );
}
