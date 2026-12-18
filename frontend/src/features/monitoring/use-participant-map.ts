"use client";

import { useMemo } from "react";
import { useParticipants } from "@/features/participants/queries";
import type { Participant } from "@/types";

export function useParticipantMap(examSessionId: string | undefined) {
  const participantsQuery = useParticipants(examSessionId);

  const participantsById = useMemo(() => {
    const map = new Map<string, Participant>();
    for (const participant of participantsQuery.data ?? []) {
      map.set(participant.id, participant);
    }
    return map;
  }, [participantsQuery.data]);

  const studentNames = useMemo(() => {
    const map = new Map<string, string>();
    for (const participant of participantsQuery.data ?? []) {
      if (participant.student_name) {
        map.set(participant.student_id, participant.student_name);
      }
    }
    return map;
  }, [participantsQuery.data]);

  return {
    participantsQuery,
    participantsById,
    studentNames,
  };
}
