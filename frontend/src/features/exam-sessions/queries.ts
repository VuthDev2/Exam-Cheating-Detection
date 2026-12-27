"use client";

import {
  keepPreviousData,
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  examAnswersApi,
  examAttemptsApi,
  examSessionsApi,
  examsApi,
  type ListExamSessionsParams,
} from "@/lib/api";
import type {
  Exam,
  ExamAnswer,
  ExamAttempt,
  ExamSession,
  Participant,
  StudentExamQuestion,
  StudentExamSessionContext,
  SubmissionReceipt,
} from "@/types";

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

export const sessionSupervisorsQueryKeys = {
  list: (sessionId: string) =>
    ["admin", "exam-sessions", "supervisors", sessionId] as const,
  supervisorOptions: [
    "admin",
    "users",
    "list",
    "active-supervisors",
  ] as const,
};

export const studentExamSessionsQueryKeys = {
  all: ["student", "exam-sessions"] as const,
  list: ["student", "exam-sessions", "list"] as const,
  context: (sessionId: string) =>
    ["student", "exam-sessions", "context", sessionId] as const,
};

export function useStudentExamSessions() {
  return useQuery<ExamSession[]>({
    queryKey: studentExamSessionsQueryKeys.list,
    queryFn: () => examSessionsApi.mySessions(),
  });
}

/** Safe student context for one assigned session. */
export function useStudentExamContext(sessionId: string | undefined) {
  return useQuery<StudentExamSessionContext>({
    queryKey: studentExamSessionsQueryKeys.context(sessionId ?? ""),
    queryFn: () => examSessionsApi.getStudentContext(sessionId as string),
    enabled: Boolean(sessionId),
    retry: false,
  });
}

/**
 * Load safe student context for a list of sessions so each row can show the
 * real exam title. A failed context request is ignored and the row falls back
 * to a neutral title.
 */
export function useStudentExamContexts(sessionIds: string[]) {
  const queries = useQueries({
    queries: sessionIds.map((sessionId) => ({
      queryKey: studentExamSessionsQueryKeys.context(sessionId),
      queryFn: () => examSessionsApi.getStudentContext(sessionId),
      enabled: Boolean(sessionId),
      retry: false,
      staleTime: 30_000,
    })),
  });

  const contexts = new Map<string, StudentExamSessionContext>();
  queries.forEach((result, index) => {
    if (result.data) contexts.set(sessionIds[index], result.data);
  });

  return {
    contexts,
    isLoading: queries.some((result) => result.isLoading),
  };
}

/**
 * Direct participation records for student sessions. This is a fallback when
 * the aggregate student-context endpoint is unavailable.
 */
export function useStudentParticipations(sessionIds: string[]) {
  const queries = useQueries({
    queries: sessionIds.map((sessionId) => ({
      queryKey: ["student", "exam-sessions", "participation", sessionId] as const,
      queryFn: () => examSessionsApi.myParticipation(sessionId),
      enabled: Boolean(sessionId),
      retry: false,
      staleTime: 30_000,
    })),
  });

  const participations = new Map<string, Participant>();
  queries.forEach((result, index) => {
    if (result.data) participations.set(sessionIds[index], result.data);
  });

  return {
    participations,
    isLoading: queries.some((result) => result.isLoading),
  };
}

export const studentExamAttemptQueryKeys = {
  attempt: (sessionId: string) =>
    ["student", "exam-sessions", sessionId, "attempt"] as const,
  questions: (sessionId: string) =>
    ["student", "exam-sessions", sessionId, "attempt", "questions"] as const,
};

export function useStudentExamAttempt(sessionId: string | undefined) {
  return useQuery<ExamAttempt>({
    queryKey: studentExamAttemptQueryKeys.attempt(sessionId ?? ""),
    queryFn: () => examAttemptsApi.get(sessionId as string),
    enabled: Boolean(sessionId),
    retry: false,
  });
}

export function useCreateStudentExamAttempt(sessionId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => examAttemptsApi.create(sessionId),
    onSuccess: (attempt) => {
      queryClient.setQueryData(
        studentExamAttemptQueryKeys.attempt(sessionId),
        attempt
      );
      void queryClient.invalidateQueries({
        queryKey: studentExamAttemptQueryKeys.questions(sessionId),
      });
      void queryClient.invalidateQueries({
        queryKey: studentExamAttemptQueryKeys.attempt(sessionId),
      });
    },
  });
}

export function useStudentExamAttemptQuestions(
  sessionId: string | undefined,
  enabled = true
) {
  return useQuery<StudentExamQuestion[]>({
    queryKey: studentExamAttemptQueryKeys.questions(sessionId ?? ""),
    queryFn: () => examAttemptsApi.questions(sessionId as string),
    enabled: Boolean(sessionId) && enabled,
    retry: false,
  });
}

export const studentExamAnswersQueryKeys = {
  list: (sessionId: string) =>
    ["student", "exam-sessions", sessionId, "attempt", "answers"] as const,
};

export function useStudentExamAnswers(
  sessionId: string | undefined,
  enabled = true
) {
  return useQuery<ExamAnswer[]>({
    queryKey: studentExamAnswersQueryKeys.list(sessionId ?? ""),
    queryFn: () => examAnswersApi.list(sessionId as string),
    enabled: Boolean(sessionId) && enabled,
    retry: false,
  });
}

export function useSaveStudentExamAnswer(sessionId: string) {
  return useMutation({
    mutationFn: ({
      questionId,
      payload,
    }: {
      questionId: string;
      payload: Parameters<typeof examAnswersApi.save>[2];
    }) => examAnswersApi.save(sessionId, questionId, payload),
    // Keep local edits authoritative; do not refetch on every save.
  });
}

export function useSubmitStudentExamAttempt(sessionId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => examAttemptsApi.submit(sessionId),
    onSuccess: (attempt) => {
      queryClient.setQueryData(
        studentExamAttemptQueryKeys.attempt(sessionId),
        attempt
      );
      void queryClient.invalidateQueries({
        queryKey: studentExamAttemptQueryKeys.attempt(sessionId),
      });
      void queryClient.invalidateQueries({
        queryKey: ["student", "exam-sessions", sessionId, "receipt"] as const,
      });
    },
  });
}

export function useStudentSubmissionReceipt(
  sessionId: string | undefined,
  enabled = true
) {
  return useQuery<SubmissionReceipt>({
    queryKey: ["student", "exam-sessions", sessionId, "receipt"] as const,
    queryFn: () => examAttemptsApi.receipt(sessionId as string),
    enabled: Boolean(sessionId) && enabled,
    retry: false,
  });
}
