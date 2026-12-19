"use client";

import Link from "next/link";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { DetailItem, DetailList } from "@/components/ui/detail-list";
import { StatusBadge } from "@/components/ui/status-badge";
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
  userDetailHref,
  userDetailLabel = "View user account",
  fetchStudentProfile = true,
}: {
  participant: Participant | null;
  onOpenChange: (open: boolean) => void;
  userDetailHref?: (studentId: string) => string;
  userDetailLabel?: string;
  fetchStudentProfile?: boolean;
}) {
  const student = useStudentDetail(
    fetchStudentProfile ? participant?.student_id : undefined
  );

  const studentName = fetchStudentProfile
    ? student.isLoading
      ? "Loading…"
      : student.data
        ? student.data.full_name
        : "Unavailable"
    : participant?.student_name ?? "Not available in participant record";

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
                Registration status and student identifying information for
                this exam session.
              </DialogDescription>
            </DialogHeader>

            <DetailList>
              <DetailItem label="Student" wide>
                <span className="font-medium">{studentName}</span>
                {fetchStudentProfile && student.data && (
                  <span className="mt-0.5 block text-secondary">
                    {student.data.email}
                  </span>
                )}
              </DetailItem>
              <DetailItem label="Join status">
                <StatusBadge
                  tone={
                    PARTICIPANT_STATUS_BADGE_VARIANT[
                      participant.join_status
                    ] ?? "neutral"
                  }
                >
                  {participantStatusLabel(participant.join_status)}
                </StatusBadge>
              </DetailItem>
              <DetailItem label="Student ID" mono>
                {participant.student_id}
              </DetailItem>
              <DetailItem label="Participant ID" mono>
                {participant.id}
              </DetailItem>
              <DetailItem label="Joined at">
                {formatDateTime(participant.joined_at)}
              </DetailItem>
              <DetailItem label="Submitted at">
                {formatDateTime(participant.submitted_at)}
              </DetailItem>
              <DetailItem label="Created">
                {formatDateTime(participant.created_at)}
              </DetailItem>
              <DetailItem label="Last updated">
                {formatDateTime(participant.updated_at)}
              </DetailItem>
            </DetailList>

            <p className="text-xs leading-5 text-secondary">
              Only participant information for the selected exam session is
              shown here. Account settings are managed by administrators.
            </p>

            <DialogFooter>
              <Button asChild variant="secondary" size="sm">
                <Link
                  prefetch={false}
                  href={
                    userDetailHref
                      ? userDetailHref(participant.student_id)
                      : `/admin/users/${participant.student_id}`
                  }
                >
                  {userDetailLabel}
                </Link>
              </Button>
            </DialogFooter>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
