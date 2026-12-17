"use client";

import { useQuery } from "@tanstack/react-query";
import { examSessionsApi, examsApi, usersApi } from "@/lib/api";
import type { Exam, ExamSession, User } from "@/types";

const USERS_LIMIT = 200;
const RECENT_LIMIT = 5;

export const dashboardQueryKeys = {
  all: ["admin", "dashboard"] as const,
  users: ["admin", "dashboard", "users"] as const,
  examCount: (status: "draft" | "published" | "archived") =>
    ["admin", "dashboard", "exam-count", status] as const,
  recentExams: ["admin", "dashboard", "recent-exams"] as const,
  sessions: ["admin", "dashboard", "sessions"] as const,
};

export function useDashboardUsers() {
  return useQuery<User[]>({
    queryKey: dashboardQueryKeys.users,
    queryFn: () => usersApi.list({ limit: USERS_LIMIT }),
  });
}

export function useExamCount(status: "draft" | "published" | "archived") {
  return useQuery({
    queryKey: dashboardQueryKeys.examCount(status),
    queryFn: () => examsApi.list({ limit: 1, status }),
  });
}

export function useExamSessionsOverview() {
  return useQuery({
    queryKey: dashboardQueryKeys.sessions,
    queryFn: () => examSessionsApi.list({ limit: RECENT_LIMIT }),
  });
}

export function useRecentExams() {
  return useQuery<{ items: Exam[]; total: number }>({
    queryKey: dashboardQueryKeys.recentExams,
    queryFn: async () => {
      // The backend orders exams by created_at ascending. A single small
      // count request gives the total, then the final page holds the newest.
      const first = await examsApi.list({ limit: 1, offset: 0 });
      const total = first.total;
      if (total === 0) {
        return { items: [], total };
      }
      const offset = Math.max(0, total - RECENT_LIMIT);
      const latest = await examsApi.list({
        limit: RECENT_LIMIT,
        offset,
      });
      return { items: [...latest.items].reverse(), total };
    },
  });
}

export type { Exam, ExamSession };
