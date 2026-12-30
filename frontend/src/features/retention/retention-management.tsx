"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus, Play } from "lucide-react";
import { toast } from "sonner";
import { AlertMessage } from "@/components/feedback/alert-message";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { LoadingState } from "@/components/feedback/loading-state";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { StatusBadge } from "@/components/ui/status-badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { retentionApi } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDate, formatDateTime } from "@/lib/format";
import {
  RETENTION_APPROVAL_LABELS,
  RETENTION_APPROVAL_TONES,
  retentionCategoryLabel,
} from "@/features/retention/constants";
import { retentionQueryKeys, useRetentionPolicies } from "@/features/retention/queries";
import { RetentionPolicyFormDialog } from "@/features/retention/policy-form-dialog";
import type { RetentionDryRunReport, RetentionPolicy } from "@/types";

type PolicyAction = "approve" | "activate" | "deactivate" | "revoke";

interface PendingAction {
  policy: RetentionPolicy;
  action: PolicyAction;
}

const ACTION_COPY: Record<
  PolicyAction,
  {
    title: string;
    confirmLabel: string;
    destructive: boolean;
    describe: (policy: RetentionPolicy) => string;
  }
> = {
  approve: {
    title: "Approve retention policy",
    confirmLabel: "Approve",
    destructive: false,
    describe: (policy) =>
      `Approve ${retentionCategoryLabel(policy.record_category)} (${policy.policy_version})? The policy gets today's effective date. You are recorded as the approving authority.`,
  },
  activate: {
    title: "Activate retention policy",
    confirmLabel: "Activate",
    destructive: false,
    describe: (policy) =>
      `Activate ${retentionCategoryLabel(policy.record_category)} (${policy.policy_version})? Other active policies in the same category become inactive.`,
  },
  deactivate: {
    title: "Deactivate retention policy",
    confirmLabel: "Deactivate",
    destructive: false,
    describe: (policy) =>
      `Deactivate ${retentionCategoryLabel(policy.record_category)} (${policy.policy_version})? It will no longer be included in dry-run checks.`,
  },
  revoke: {
    title: "Revoke retention policy",
    confirmLabel: "Revoke",
    destructive: true,
    describe: (policy) =>
      `Revoke ${retentionCategoryLabel(policy.record_category)} (${policy.policy_version})? A revoked policy cannot be approved or activated again.`,
  },
};

function runPolicyAction(policy: RetentionPolicy, action: PolicyAction) {
  switch (action) {
    case "approve":
      return retentionApi.approve(policy.id, {});
    case "activate":
      return retentionApi.activate(policy.id);
    case "deactivate":
      return retentionApi.deactivate(policy.id);
    case "revoke":
      return retentionApi.revoke(policy.id);
  }
}

export function RetentionManagement() {
  const queryClient = useQueryClient();
  const [formOpen, setFormOpen] = useState(false);
  const [editingPolicy, setEditingPolicy] = useState<RetentionPolicy | undefined>(
    undefined
  );
  const [pendingAction, setPendingAction] = useState<PendingAction | null>(
    null
  );

  const query = useRetentionPolicies();
  const policies = query.data ?? [];

  const actionMutation = useMutation({
    mutationFn: ({ policy, action }: PendingAction) =>
      runPolicyAction(policy, action),
  });

  const evaluateMutation = useMutation({
    mutationFn: () => retentionApi.evaluateAll(),
  });

  const handleConfirm = async () => {
    if (!pendingAction) return;
    try {
      await actionMutation.mutateAsync(pendingAction);
      const label = ACTION_COPY[pendingAction.action].confirmLabel.toLowerCase();
      toast.success(`Policy ${label}d.`);
      void queryClient.invalidateQueries({ queryKey: retentionQueryKeys.all });
      setPendingAction(null);
    } catch (error) {
      toast.error(getApiErrorMessage(error));
      setPendingAction(null);
    }
  };

  const handleEvaluate = async () => {
    try {
      await evaluateMutation.mutateAsync();
      toast.success("Dry-run check complete. No records were deleted.");
    } catch (error) {
      toast.error(getApiErrorMessage(error));
    }
  };

  const openEdit = (policy: RetentionPolicy) => {
    setEditingPolicy(policy);
    setFormOpen(true);
  };

  const actionCopy = pendingAction
    ? ACTION_COPY[pendingAction.action]
    : undefined;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Retention policies"
        description="Set retention rules for each record category and check which records are old enough to be candidates for deletion."
        actions={
          <Button
            onClick={() => {
              setEditingPolicy(undefined);
              setFormOpen(true);
            }}
          >
            <Plus className="mr-2 h-4 w-4" aria-hidden="true" />
            New policy
          </Button>
        }
      />

      <AlertMessage tone="info" title="Policies do not delete records">
        A policy only sets a rule. Approve and activate a policy before a
        dry-run check includes it. No data is deleted from this page.
      </AlertMessage>

      <Card>
        <CardHeader>
          <CardTitle>Policies</CardTitle>
          <CardDescription>
            Draft policies can be edited. Approved policies can be activated
            once they are effective.
          </CardDescription>
        </CardHeader>

        {query.isLoading ? (
          <LoadingState label="Loading retention policies…" />
        ) : query.isError ? (
          <ErrorState
            message={getApiErrorMessage(query.error)}
            onRetry={() => void query.refetch()}
          />
        ) : policies.length === 0 ? (
          <EmptyState
            title="No retention policies"
            description="Create a policy to define how long records in a category are kept."
            action={
              <Button
                onClick={() => {
                  setEditingPolicy(undefined);
                  setFormOpen(true);
                }}
              >
                <Plus className="mr-2 h-4 w-4" aria-hidden="true" />
                New policy
              </Button>
            }
          />
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Record category</TableHead>
                <TableHead>Version</TableHead>
                <TableHead>Retention period</TableHead>
                <TableHead>Approval</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Effective date</TableHead>
                <TableHead>
                  <span className="sr-only">Actions</span>
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {policies.map((policy) => (
                <TableRow key={policy.id}>
                  <TableCell className="font-medium">
                    {retentionCategoryLabel(policy.record_category)}
                  </TableCell>
                  <TableCell>{policy.policy_version}</TableCell>
                  <TableCell>
                    {policy.retention_duration_days != null
                      ? `${policy.retention_duration_days} days`
                      : "No duration set"}
                  </TableCell>
                  <TableCell>
                    <StatusBadge
                      tone={
                        RETENTION_APPROVAL_TONES[policy.approval_status] ??
                        "neutral"
                      }
                    >
                      {RETENTION_APPROVAL_LABELS[policy.approval_status] ??
                        policy.approval_status}
                    </StatusBadge>
                  </TableCell>
                  <TableCell>
                    <StatusBadge tone={policy.active ? "success" : "neutral"}>
                      {policy.active ? "Active" : "Inactive"}
                    </StatusBadge>
                  </TableCell>
                  <TableCell className="whitespace-nowrap text-secondary">
                    {formatDate(policy.effective_date)}
                  </TableCell>
                  <TableCell>
                    <div className="flex flex-wrap justify-end gap-2">
                      {policy.approval_status === "draft" && (
                        <>
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => openEdit(policy)}
                            disabled={actionMutation.isPending}
                          >
                            Edit
                          </Button>
                          <Button
                            size="sm"
                            onClick={() =>
                              setPendingAction({
                                policy,
                                action: "approve",
                              })
                            }
                            disabled={
                              actionMutation.isPending ||
                              policy.retention_duration_days == null
                            }
                            title={
                              policy.retention_duration_days == null
                                ? "Set a retention period before approval."
                                : undefined
                            }
                          >
                            Approve
                          </Button>
                        </>
                      )}
                      {policy.approval_status === "approved" &&
                        !policy.active && (
                          <Button
                            size="sm"
                            onClick={() =>
                              setPendingAction({
                                policy,
                                action: "activate",
                              })
                            }
                            disabled={actionMutation.isPending}
                          >
                            Activate
                          </Button>
                        )}
                      {policy.active && (
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() =>
                            setPendingAction({
                              policy,
                              action: "deactivate",
                            })
                          }
                          disabled={actionMutation.isPending}
                        >
                          Deactivate
                        </Button>
                      )}
                      {policy.approval_status !== "revoked" && !policy.active && (
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() =>
                            setPendingAction({
                              policy,
                              action: "revoke",
                            })
                          }
                          disabled={actionMutation.isPending}
                        >
                          Revoke
                        </Button>
                      )}
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Card>

      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <CardTitle>Dry-run check</CardTitle>
            <CardDescription>
              Lists records older than the retention period for each active,
              approved policy. This check is read-only and never deletes
              records.
            </CardDescription>
          </div>
          <Button
            onClick={() => void handleEvaluate()}
            loading={evaluateMutation.isPending}
          >
            <Play className="mr-2 h-4 w-4" aria-hidden="true" />
            Run dry-run check
          </Button>
        </CardHeader>
        <CardContent className="space-y-4">
          {evaluateMutation.isError && (
            <AlertMessage tone="danger" role="alert">
              {getApiErrorMessage(evaluateMutation.error)}
            </AlertMessage>
          )}

          {!evaluateMutation.data &&
            !evaluateMutation.isError &&
            !evaluateMutation.isPending && (
              <p className="text-sm text-secondary">
                Run a dry-run check to see candidate counts for active policies.
              </p>
            )}

          {evaluateMutation.data && evaluateMutation.data.length === 0 && (
            <AlertMessage tone="info">
              No active, approved policies are eligible for a dry-run check.
            </AlertMessage>
          )}

          {evaluateMutation.data?.map((report) => (
            <DryRunReportCard key={report.evaluation_id} report={report} />
          ))}
        </CardContent>
      </Card>

      <RetentionPolicyFormDialog
        open={formOpen}
        onOpenChange={(open) => {
          setFormOpen(open);
          if (!open) setEditingPolicy(undefined);
        }}
        policy={editingPolicy}
      />

      <ConfirmDialog
        open={pendingAction !== null}
        onOpenChange={(open) => {
          if (!open) setPendingAction(null);
        }}
        title={actionCopy?.title ?? ""}
        description={
          pendingAction ? actionCopy!.describe(pendingAction.policy) : ""
        }
        confirmLabel={actionCopy?.confirmLabel}
        destructive={actionCopy?.destructive ?? false}
        loading={actionMutation.isPending}
        onConfirm={() => void handleConfirm()}
      />
    </div>
  );
}

function DryRunReportCard({ report }: { report: RetentionDryRunReport }) {
  const dependentEntries = Object.entries(report.dependent_counts ?? {});

  return (
    <div className="rounded-lg border border-border p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="font-medium text-foreground">
          {retentionCategoryLabel(report.record_category)} (
          {report.policy_version})
        </p>
        <p className="text-xs text-secondary">
          Evaluated {formatDateTime(report.evaluated_at)}
        </p>
      </div>

      {report.unsupported && (
        <div className="mt-3">
          <AlertMessage tone="warning">
            This record category is not supported for evaluation.
          </AlertMessage>
        </div>
      )}

      <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div>
          <dt className="text-xs text-secondary">Candidate records</dt>
          <dd className="text-lg font-semibold text-foreground">
            {report.candidate_count}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-secondary">Excluded</dt>
          <dd className="text-lg font-semibold text-foreground">
            {report.excluded_count}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-secondary">Blocked</dt>
          <dd className="text-lg font-semibold text-foreground">
            {report.blocked_count}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-secondary">Legal hold</dt>
          <dd className="text-sm font-medium text-foreground">
            {report.legal_hold_status === "supported"
              ? "Supported"
              : "Not supported"}
          </dd>
        </div>
      </dl>

      {dependentEntries.length > 0 && (
        <p className="mt-3 text-sm text-secondary">
          Related records:{" "}
          {dependentEntries
            .map(([name, count]) => `${count} ${name.replace(/_/g, " ")}`)
            .join(", ")}
        </p>
      )}

      {report.eligibility_rules && (
        <p className="mt-2 text-xs leading-5 text-secondary">
          {report.eligibility_rules}
        </p>
      )}
    </div>
  );
}
