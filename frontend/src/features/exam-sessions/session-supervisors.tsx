"use client";

import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { UserMinus, UserPlus } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { StatusBadge } from "@/components/ui/status-badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { AlertMessage } from "@/components/feedback/alert-message";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { examSessionsApi, usersApi } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime } from "@/lib/format";
import { sessionSupervisorsQueryKeys } from "@/features/exam-sessions/queries";
import type { SupervisorAssignment } from "@/types";

export function SessionSupervisors({ sessionId }: { sessionId: string }) {
  const queryClient = useQueryClient();
  const [selectedSupervisorId, setSelectedSupervisorId] = useState<
    string | undefined
  >(undefined);
  const [actionError, setActionError] = useState<string | null>(null);
  const [unassignTarget, setUnassignTarget] =
    useState<SupervisorAssignment | null>(null);

  const query = useQuery<{ items: SupervisorAssignment[] }>({
    queryKey: sessionSupervisorsQueryKeys.list(sessionId),
    queryFn: () => examSessionsApi.listSupervisors(sessionId, true),
    enabled: Boolean(sessionId),
  });

  const supervisors = useQuery({
    queryKey: sessionSupervisorsQueryKeys.supervisorOptions,
    queryFn: () =>
      usersApi.list({ role: "supervisor", status: "active", limit: 100 }),
  });

  const items = useMemo(() => query.data?.items ?? [], [query.data]);
  const active = useMemo(
    () => items.filter((item) => item.unassigned_at === null),
    [items]
  );
  const history = useMemo(
    () => items.filter((item) => item.unassigned_at !== null),
    [items]
  );

  const activeIds = useMemo(
    () => new Set(active.map((item) => item.supervisor_id)),
    [active]
  );
  const availableSupervisors = useMemo(
    () =>
      (supervisors.data ?? []).filter(
        (supervisor) => !activeIds.has(supervisor.id)
      ),
    [supervisors.data, activeIds]
  );

  const invalidate = () => {
    void queryClient.invalidateQueries({
      queryKey: sessionSupervisorsQueryKeys.list(sessionId),
    });
  };

  const assignMutation = useMutation({
    mutationFn: (supervisorId: string) =>
      examSessionsApi.assignSupervisor(sessionId, supervisorId),
  });

  const unassignMutation = useMutation({
    mutationFn: (supervisorId: string) =>
      examSessionsApi.unassignSupervisor(sessionId, supervisorId),
  });

  const handleAssign = async () => {
    if (!selectedSupervisorId) return;
    setActionError(null);
    try {
      await assignMutation.mutateAsync(selectedSupervisorId);
      toast.success("Supervisor assigned.");
      setSelectedSupervisorId(undefined);
      invalidate();
    } catch (error) {
      const message = getApiErrorMessage(error);
      setActionError(message);
      toast.error(message);
    }
  };

  const handleUnassign = async () => {
    if (!unassignTarget) return;
    setActionError(null);
    try {
      await unassignMutation.mutateAsync(unassignTarget.supervisor_id);
      toast.success("Supervisor unassigned.");
      setUnassignTarget(null);
      invalidate();
    } catch (error) {
      const message = getApiErrorMessage(error);
      setActionError(message);
      toast.error(message);
      setUnassignTarget(null);
    }
  };

  const pending = assignMutation.isPending || unassignMutation.isPending;

  return (
    <Card>
      <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <CardTitle>Supervisors</CardTitle>
          <CardDescription>
            Only assigned supervisors can supervise this session.
          </CardDescription>
        </div>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          <Select
            value={selectedSupervisorId}
            onValueChange={setSelectedSupervisorId}
          >
            <SelectTrigger
              aria-label="Select supervisor"
              className="sm:w-64"
            >
              <SelectValue placeholder="Select supervisor" />
            </SelectTrigger>
            <SelectContent>
              {availableSupervisors.length === 0 ? (
                <SelectItem value="__none" disabled>
                  {supervisors.isLoading
                    ? "Loading supervisors…"
                    : "No available supervisors"}
                </SelectItem>
              ) : (
                availableSupervisors.map((supervisor) => (
                  <SelectItem key={supervisor.id} value={supervisor.id}>
                    {supervisor.full_name}
                  </SelectItem>
                ))
              )}
            </SelectContent>
          </Select>
          <Button
            size="sm"
            onClick={() => void handleAssign()}
            disabled={!selectedSupervisorId || pending}
          >
            <UserPlus className="mr-2 h-4 w-4" aria-hidden="true" />
            Assign
          </Button>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {actionError && (
          <AlertMessage tone="danger" role="alert">
            {actionError}
          </AlertMessage>
        )}

        {query.isLoading ? (
          <p className="text-sm text-secondary">Loading supervisors…</p>
        ) : query.isError ? (
          <p role="alert" className="text-sm text-danger">
            {getApiErrorMessage(query.error)}
          </p>
        ) : active.length === 0 ? (
          <p className="text-sm text-secondary">
            No supervisors are assigned to this session.
          </p>
        ) : (
          <div className="divide-y divide-border">
            {active.map((assignment) => (
              <div
                key={assignment.id}
                className="flex flex-col gap-2 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="min-w-0">
                  <p className="font-medium text-foreground">
                    {assignment.supervisor_name}
                  </p>
                  <p className="text-xs text-secondary">
                    {assignment.supervisor_email}
                  </p>
                  <p className="mt-0.5 text-xs text-secondary">
                    Assigned {formatDateTime(assignment.assigned_at)}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <StatusBadge
                    tone={
                      assignment.supervisor_status === "active"
                        ? "success"
                        : "neutral"
                    }
                  >
                    {assignment.supervisor_status === "active"
                      ? "Active"
                      : "Disabled"}
                  </StatusBadge>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => setUnassignTarget(assignment)}
                    disabled={pending}
                  >
                    <UserMinus
                      className="mr-1.5 h-3.5 w-3.5"
                      aria-hidden="true"
                    />
                    Unassign
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}

        {history.length > 0 && (
          <div className="space-y-2 border-t border-border pt-4">
            <h3 className="text-sm font-medium text-foreground">
              Assignment history
            </h3>
            <div className="divide-y divide-border">
              {history.map((assignment) => (
                <div
                  key={assignment.id}
                  className="flex flex-col gap-1 py-2 text-sm first:pt-0 last:pb-0 sm:flex-row sm:items-center sm:justify-between"
                >
                  <span className="text-foreground">
                    {assignment.supervisor_name}
                  </span>
                  <span className="text-xs text-secondary">
                    {formatDateTime(assignment.assigned_at)} –{" "}
                    {formatDateTime(assignment.unassigned_at)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </CardContent>

      <ConfirmDialog
        open={unassignTarget !== null}
        onOpenChange={(open) => {
          if (!open) setUnassignTarget(null);
        }}
        title="Unassign supervisor"
        description={
          unassignTarget
            ? `Unassign ${unassignTarget.supervisor_name} from this session? The supervisor will lose access to this session. Past reviews and assignment history stay available.`
            : "Unassign this supervisor from this session?"
        }
        confirmLabel="Unassign"
        destructive
        loading={unassignMutation.isPending}
        onConfirm={() => void handleUnassign()}
      />
    </Card>
  );
}
