"use client";

import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { formatDateTime } from "@/lib/format";
import {
  PARTICIPANT_STATUS_BADGE_VARIANT,
  participantStatusLabel,
} from "@/features/participants/constants";
import { useStudentDetail } from "@/features/participants/queries";
import type { Participant } from "@/types";

export function ParticipantDetailDialog({
  participant,
  onOpenChange,
}: {
  participant: Participant | null;
  onOpenChange: (open: boolean) => void;
}) {
  const student = useStudentDetail(participant?.student_id);

  return (
    <Dialog
      open={participant !== null}
      onOpenChange={(open) => {
        if (!open) onOpenChange(false);
      }}
    >
      <DialogContent>
        {participant && (
          <>
            <DialogHeader>
              <DialogTitle>Participant details</DialogTitle>
              <DialogDescription>
                Registration status and student account information.
              </DialogDescription>
            </DialogHeader>

            <dl className="grid gap-x-6 gap-y-4 sm:grid-cols-2">
              <div>
                <dt className="text-sm text-secondary">Student</dt>
                <dd className="mt-1 text-sm font-medium text-foreground">
                  {student.isLoading
                    ? "Loading…"
                    : student.data
                      ? student.data.full_name
                      : "Unavailable"}
                </dd>
                {student.data && (
                  <dd className="text-sm text-secondary">
                    {student.data.email}
                  </dd>
                )}
              </div>
              <div>
                <dt className="text-sm text-secondary">Status</dt>
                <dd className="mt-1">
                  <Badge
                    variant={
                      PARTICIPANT_STATUS_BADGE_VARIANT[
                        participant.join_status
                      ] ?? "default"
                    }
                  >
                    {participantStatusLabel(participant.join_status)}
                  </Badge>
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Student ID</dt>
                <dd className="mt-1 break-all font-mono text-xs text-foreground">
                  {participant.student_id}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Participant ID</dt>
                <dd className="mt-1 break-all font-mono text-xs text-foreground">
                  {participant.id}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Joined at</dt>
                <dd className="mt-1 text-sm text-foreground">
                  {formatDateTime(participant.joined_at)}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Submitted at</dt>
                <dd className="mt-1 text-sm text-foreground">
                  {formatDateTime(participant.submitted_at)}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Created</dt>
                <dd className="mt-1 text-sm text-foreground">
                  {formatDateTime(participant.created_at)}
                </dd>
              </div>
              <div>
                <dt className="text-sm text-secondary">Last updated</dt>
                <dd className="mt-1 text-sm text-foreground">
                  {formatDateTime(participant.updated_at)}
                </dd>
              </div>
            </dl>

            <DialogFooter>
              <Button asChild variant="secondary" size="sm">
                <Link href={`/admin/users/${participant.student_id}`}>
                  View user account
                </Link>
              </Button>
            </DialogFooter>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
