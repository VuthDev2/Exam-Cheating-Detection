"use client";

import { useQuery } from "@tanstack/react-query";
import { participantsApi, usersApi } from "@/lib/api";
import type { Participant, User } from "@/types";

export const participantsQueryKeys = {
  all: ["admin", "participants"] as const,
  list: (sessionId: string) =>
    ["admin", "participants", "list", sessionId] as const,
  studentOptions: ["admin", "users", "list", "active-students"] as const,
  studentDetail: (studentId: string) =>
    ["admin", "users", "detail", studentId] as const,
};

export function useParticipants(sessionId: string | undefined) {
  return useQuery<Participant[]>({
    queryKey: participantsQueryKeys.list(sessionId ?? ""),
    queryFn: () => participantsApi.list(sessionId as string),
    enabled: Boolean(sessionId),
  });
}

export function useActiveStudentOptions() {
  return useQuery<User[]>({
    queryKey: participantsQueryKeys.studentOptions,
    queryFn: () =>
      usersApi.list({ role: "student", status: "active", limit: 200 }),
  });
}

export function useStudentDetail(studentId: string | undefined) {
  return useQuery<User>({
    queryKey: participantsQueryKeys.studentDetail(studentId ?? ""),
    queryFn: () => usersApi.get(studentId as string),
    enabled: Boolean(studentId),
  });
}
