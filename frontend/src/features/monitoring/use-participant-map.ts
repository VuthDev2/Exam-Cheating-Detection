"use client";

import { useMemo } from "react";
import {
  useActiveStudentOptions,
  useParticipants,
} from "@/features/participants/queries";
import type { Participant } from "@/types";

export function useParticipantMap(examSessionId: string | undefined) {
  const participantsQuery = useParticipants(examSessionId);
  const studentsQuery = useActiveStudentOptions();

  const participantsById = useMemo(() => {
    const map = new Map<string, Participant>();
    for (const participant of participantsQuery.data ?? []) {
      map.set(participant.id, participant);
    }
    return map;
  }, [participantsQuery.data]);

  const studentNames = useMemo(() => {
    const map = new Map<string, string>();
    for (const student of studentsQuery.data ?? []) {
      map.set(student.id, student.full_name);
    }
    return map;
  }, [studentsQuery.data]);

  return {
    participantsQuery,
    studentsQuery,
    participantsById,
    studentNames,
  };
}
