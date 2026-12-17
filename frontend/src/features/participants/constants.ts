import type { BadgeProps } from "@/components/ui/badge";
import type { ParticipantJoinStatus } from "@/types";

export const PARTICIPANT_STATUSES: readonly ParticipantJoinStatus[] = [
  "invited",
  "joined",
  "submitted",
  "absent",
];

export const PARTICIPANT_STATUS_LABELS: Record<
  ParticipantJoinStatus,
  string
> = {
  invited: "Invited",
  joined: "Joined",
  submitted: "Submitted",
  absent: "Absent",
};

export const PARTICIPANT_STATUS_BADGE_VARIANT: Record<
  ParticipantJoinStatus,
  BadgeProps["variant"]
> = {
  invited: "default",
  joined: "primary",
  submitted: "success",
  absent: "danger",
};

export function participantStatusLabel(status: ParticipantJoinStatus) {
  return PARTICIPANT_STATUS_LABELS[status] ?? status;
}

// Matches backend PARTICIPANT_PATCH_TRANSITIONS.
export function canMarkParticipantAbsent(status: ParticipantJoinStatus) {
  return status === "invited" || status === "joined";
}
