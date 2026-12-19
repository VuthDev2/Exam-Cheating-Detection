"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  examSessionsApi,
  examsApi,
  type ListExamSessionsParams,
} from "@/lib/api";
import type { Exam, ExamSession } from "@/types";

export const EXAM_SESSIONS_PAGE_SIZE = 10;

export const examSessionsQueryKeys = {
  all: ["admin", "exam-sessions"] as const,
  list: (params: ListExamSessionsParams) =>
    ["admin", "exam-sessions", "list", params] as const,
  detail: (id: string) =>
    ["admin", "exam-sessions", "detail", id] as const,
  forExam: (examId: string) =>
    ["admin", "exam-sessions", "for-exam", examId] as const,
  examOptions: ["admin", "exams", "options"] as const,
};

export function useExamSessionList(params: {
  page: number;
  examId?: string;
  status?: ListExamSessionsParams["status"];
}) {
  const { page, examId, status } = params;
  const queryParams: ListExamSessionsParams = {
    limit: EXAM_SESSIONS_PAGE_SIZE,
    offset: (page - 1) * EXAM_SESSIONS_PAGE_SIZE,
    exam_id: examId,
    status,
  };

  return useQuery({
    queryKey: examSessionsQueryKeys.list(queryParams),
    queryFn: () => examSessionsApi.list(queryParams),
    placeholderData: keepPreviousData,
  });
}

export function useExamSession(id: string | undefined) {
  return useQuery({
    queryKey: examSessionsQueryKeys.detail(id ?? ""),
    queryFn: () => examSessionsApi.get(id as string),
    enabled: Boolean(id),
  });
}

export function useExamSessionsForExam(examId: string, limit = 5) {
  return useQuery({
    queryKey: examSessionsQueryKeys.forExam(examId),
    queryFn: () =>
      examSessionsApi.list({ exam_id: examId, limit, offset: 0 }),
    enabled: Boolean(examId),
  });
}

export function useExamOptions() {
  return useQuery<Exam[]>({
    queryKey: examSessionsQueryKeys.examOptions,
    queryFn: async () => {
      const result = await examsApi.list({ limit: 100, offset: 0 });
      return result.items;
    },
    staleTime: 0,
    refetchOnMount: "always",
  });
}

export const studentExamSessionsQueryKeys = {
  all: ["student", "exam-sessions"] as const,
  list: ["student", "exam-sessions", "list"] as const,
};

export function useStudentExamSessions() {
  return useQuery<ExamSession[]>({
    queryKey: studentExamSessionsQueryKeys.list,
    queryFn: () => examSessionsApi.mySessions(),
  });
}
