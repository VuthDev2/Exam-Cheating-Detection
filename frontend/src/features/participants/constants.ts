import {
  PARTICIPANT_STATUS_PRESENTATION,
  getStatusPresentation,
  type StatusTone,
} from "@/lib/status";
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
  invited: PARTICIPANT_STATUS_PRESENTATION.invited.label,
  joined: PARTICIPANT_STATUS_PRESENTATION.joined.label,
  submitted: PARTICIPANT_STATUS_PRESENTATION.submitted.label,
  absent: PARTICIPANT_STATUS_PRESENTATION.absent.label,
};

/** Derived from the shared status map. Use `statusTone("participant", status)`. */
export const PARTICIPANT_STATUS_BADGE_VARIANT: Record<
  ParticipantJoinStatus,
  StatusTone
> = {
  invited: PARTICIPANT_STATUS_PRESENTATION.invited.tone,
  joined: PARTICIPANT_STATUS_PRESENTATION.joined.tone,
  submitted: PARTICIPANT_STATUS_PRESENTATION.submitted.tone,
  absent: PARTICIPANT_STATUS_PRESENTATION.absent.tone,
};

export function participantStatusLabel(status: ParticipantJoinStatus | string) {
  return getStatusPresentation("participant", status).label;
}

export function participantStatusTone(status: ParticipantJoinStatus | string) {
  return getStatusPresentation("participant", status).tone;
}

// Matches backend PARTICIPANT_PATCH_TRANSITIONS.
export function canMarkParticipantAbsent(status: ParticipantJoinStatus) {
  return status === "invited" || status === "joined";
}
