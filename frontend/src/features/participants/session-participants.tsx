"use client";

import { useMemo, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Plus, UserX } from "lucide-react";
import { DataTable } from "@/components/data-table/data-table";
import { StatusBadge } from "@/components/ui/status-badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { AlertMessage } from "@/components/feedback/alert-message";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { participantsApi } from "@/lib/api";
import { getApiErrorMessage } from "@/lib/api/errors";
import { formatDateTime, shortId } from "@/lib/format";
import {
  PARTICIPANT_STATUS_BADGE_VARIANT,
  canMarkParticipantAbsent,
  participantStatusLabel,
} from "@/features/participants/constants";
import {
  participantsQueryKeys,
  useActiveStudentOptions,
  useParticipants,
} from "@/features/participants/queries";
import { AddParticipantDialog } from "@/features/participants/add-participant-dialog";
import { ParticipantDetailDialog } from "@/features/participants/participant-detail-dialog";
import type { Participant } from "@/types";

export function SessionParticipants({
  sessionId,
  context = "admin",
}: {
  sessionId: string;
  context?: "admin" | "supervisor";
}) {
  const queryClient = useQueryClient();
  const query = useParticipants(sessionId);
  const students = useActiveStudentOptions();
  const [addOpen, setAddOpen] = useState(false);
  const [detailParticipant, setDetailParticipant] =
    useState<Participant | null>(null);
  const [absentTarget, setAbsentTarget] = useState<Participant | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const isSupervisor = context === "supervisor";

  const absentMutation = useMutation({
    mutationFn: (participantId: string) =>
      participantsApi.update(participantId, "absent"),
  });

  const studentNames = useMemo(() => {
    const map = new Map<string, string>();
    for (const student of students.data ?? []) {
      map.set(student.id, student.full_name);
    }
    return map;
  }, [students.data]);

  const assignedStudentIds = useMemo(
    () => (query.data ?? []).map((participant) => participant.student_id),
    [query.data]
  );

  const columns = useMemo<ColumnDef<Participant>[]>(
    () => [
      {
        accessorKey: "student_id",
        header: "Student",
        cell: ({ row }) => (
          <div className="min-w-0">
            <p className="max-w-[180px] break-words font-medium text-foreground lg:max-w-[240px]">
              {studentNames.get(row.original.student_id) ??
                shortId(row.original.student_id)}
            </p>
            <p className="mt-0.5 font-mono text-xs text-secondary">
              {shortId(row.original.student_id)}
            </p>
          </div>
        ),
      },
      {
        accessorKey: "join_status",
        header: "Status",
        cell: ({ row }) => (
          <StatusBadge
            tone={
              PARTICIPANT_STATUS_BADGE_VARIANT[row.original.join_status] ??
              "neutral"
            }
          >
            {participantStatusLabel(row.original.join_status)}
          </StatusBadge>
        ),
      },
      {
        accessorKey: "joined_at",
        header: "Joined",
        meta: { className: "hidden lg:table-cell" },
        cell: ({ row }) => (
          <span className="whitespace-nowrap text-secondary">
            {formatDateTime(row.original.joined_at)}
          </span>
        ),
      },
      {
        accessorKey: "submitted_at",
        header: "Submitted",
        meta: { className: "hidden xl:table-cell" },
        cell: ({ row }) => (
          <span className="whitespace-nowrap text-secondary">
            {formatDateTime(row.original.submitted_at)}
          </span>
        ),
      },
      {
        id: "actions",
        header: "",
        meta: { className: "whitespace-nowrap" },
        cell: ({ row }) => (
          <div className="flex flex-col items-stretch gap-1.5 sm:flex-row sm:items-center sm:justify-end sm:gap-2">
            <Button
              variant="secondary"
              size="sm"
              className="w-full sm:w-auto"
              onClick={() => setDetailParticipant(row.original)}
            >
              View
            </Button>
            {!isSupervisor &&
              canMarkParticipantAbsent(row.original.join_status) && (
              <Button
                variant="secondary"
                size="sm"
                className="w-full sm:w-auto"
                aria-label="Mark absent"
                onClick={() => setAbsentTarget(row.original)}
              >
                <UserX className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                <span>Mark absent</span>
              </Button>
            )}
          </div>
        ),
      },
    ],
    [studentNames, isSupervisor]
  );

  const handleMarkAbsent = async () => {
    if (!absentTarget) return;
    setActionError(null);
    try {
      await absentMutation.mutateAsync(absentTarget.id);
      toast.success("Participant marked absent.");
      void queryClient.invalidateQueries({
        queryKey: participantsQueryKeys.list(sessionId),
      });
      setAbsentTarget(null);
    } catch (error) {
      const message = getApiErrorMessage(error);
      setActionError(message);
      toast.error(message);
      setAbsentTarget(null);
    }
  };

  const count = query.data?.length;

  return (
    <Card>
      <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <CardTitle>Participants</CardTitle>
          <CardDescription>
            {count === undefined
              ? "Registered students for this session."
              : `${count} participant${count === 1 ? "" : "s"} assigned.`}
          </CardDescription>
        </div>
        {!isSupervisor && (
          <Button size="sm" onClick={() => setAddOpen(true)}>
            <Plus className="mr-2 h-4 w-4" aria-hidden="true" />
            Add participant
          </Button>
        )}
      </CardHeader>
      <CardContent className="space-y-4 px-0 pb-0 pt-0">
        {actionError && (
          <AlertMessage
            tone="danger"
            role="alert"
            className="mx-5"
          >
            {actionError}
          </AlertMessage>
        )}

        <DataTable
          columns={columns}
          data={query.data ?? []}
          loading={query.isLoading}
          error={query.isError ? getApiErrorMessage(query.error) : null}
          onRetry={() => void query.refetch()}
          emptyTitle="No participants yet"
          emptyDescription="Add an active student account to this exam session."
        />
      </CardContent>

      {!isSupervisor && (
        <AddParticipantDialog
          open={addOpen}
          onOpenChange={setAddOpen}
          sessionId={sessionId}
          assignedStudentIds={assignedStudentIds}
        />
      )}

      <ParticipantDetailDialog
        participant={detailParticipant}
        onOpenChange={(open) => {
          if (!open) setDetailParticipant(null);
        }}
        userDetailHref={
          isSupervisor
            ? (studentId) =>
                `/supervisor/users/${studentId}?exam_session_id=${sessionId}`
            : undefined
        }
        userDetailLabel={
          isSupervisor ? "View student details" : "View user account"
        }
        fetchStudentProfile={!isSupervisor}
      />

      <ConfirmDialog
        open={absentTarget !== null}
        onOpenChange={(open) => {
          if (!open) setAbsentTarget(null);
        }}
        title="Mark participant absent"
        description="Mark this participant absent? This status cannot be changed back through this screen."
        confirmLabel="Mark absent"
        destructive
        loading={absentMutation.isPending}
        onConfirm={handleMarkAbsent}
      />
    </Card>
  );
}
