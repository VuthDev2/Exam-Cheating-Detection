"use client";

import {
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  examQuestionCorrectAnswersApi,
  examQuestionsApi,
} from "@/lib/api";

export const examQuestionQueryKeys = {
  all: (examId: string) => ["admin", "exams", examId, "questions"] as const,
  list: (examId: string) => [...examQuestionQueryKeys.all(examId), "list"] as const,
};

export function useExamQuestions(examId: string | undefined) {
  return useQuery({
    queryKey: examQuestionQueryKeys.list(examId ?? ""),
    queryFn: () => examQuestionsApi.list(examId as string),
    enabled: Boolean(examId),
  });
}

export function useCreateExamQuestion(examId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: Parameters<typeof examQuestionsApi.create>[1]) =>
      examQuestionsApi.create(examId, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: examQuestionQueryKeys.list(examId),
      });
    },
  });
}

export function useUpdateExamQuestion(examId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      questionId,
      payload,
    }: {
      questionId: string;
      payload: Parameters<typeof examQuestionsApi.update>[2];
    }) => examQuestionsApi.update(examId, questionId, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: examQuestionQueryKeys.list(examId),
      });
    },
  });
}

export function useDeleteExamQuestion(examId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (questionId: string) =>
      examQuestionsApi.remove(examId, questionId),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: examQuestionQueryKeys.list(examId),
      });
    },
  });
}

export function useReorderExamQuestions(examId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (questionIds: string[]) =>
      examQuestionsApi.reorder(examId, questionIds),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: examQuestionQueryKeys.list(examId),
      });
    },
  });
}

export function useImportExamQuestions(examId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (content: string) =>
      examQuestionsApi.importQuestions(examId, content),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: examQuestionQueryKeys.list(examId),
      });
    },
  });
}

export function useCreateExamQuestionOption(examId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      questionId,
      payload,
    }: {
      questionId: string;
      payload: Parameters<typeof examQuestionsApi.createOption>[2];
    }) => examQuestionsApi.createOption(examId, questionId, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: examQuestionQueryKeys.list(examId),
      });
    },
  });
}

export function useUpdateExamQuestionOption(examId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      questionId,
      optionId,
      payload,
    }: {
      questionId: string;
      optionId: string;
      payload: Parameters<typeof examQuestionsApi.updateOption>[3];
    }) => examQuestionsApi.updateOption(examId, questionId, optionId, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: examQuestionQueryKeys.list(examId),
      });
    },
  });
}

export function useDeleteExamQuestionOption(examId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      questionId,
      optionId,
    }: {
      questionId: string;
      optionId: string;
    }) => examQuestionsApi.removeOption(examId, questionId, optionId),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: examQuestionQueryKeys.list(examId),
      });
    },
  });
}

export function useReorderExamQuestionOptions(examId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      questionId,
      optionIds,
    }: {
      questionId: string;
      optionIds: string[];
    }) => examQuestionsApi.reorderOptions(examId, questionId, optionIds),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: examQuestionQueryKeys.list(examId),
      });
    },
  });
}

export const examQuestionCorrectAnswerQueryKeys = {
  detail: (examId: string, questionId: string) =>
    ["admin", "exams", examId, "questions", questionId, "correct-answer"] as const,
};

export function useExamQuestionCorrectAnswer(
  examId: string | undefined,
  questionId: string | undefined
) {
  return useQuery({
    queryKey: examQuestionCorrectAnswerQueryKeys.detail(
      examId ?? "",
      questionId ?? ""
    ),
    queryFn: () =>
      examQuestionCorrectAnswersApi.get(
        examId as string,
        questionId as string
      ),
    enabled: Boolean(examId && questionId),
    retry: false,
  });
}

export function useCreateExamQuestionCorrectAnswer(examId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      questionId,
      payload,
    }: {
      questionId: string;
      payload: Parameters<typeof examQuestionCorrectAnswersApi.create>[2];
    }) => examQuestionCorrectAnswersApi.create(examId, questionId, payload),
    onSuccess: (_data, variables) => {
      void queryClient.invalidateQueries({
        queryKey: examQuestionCorrectAnswerQueryKeys.detail(
          examId,
          variables.questionId
        ),
      });
    },
  });
}

export function useUpdateExamQuestionCorrectAnswer(examId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      questionId,
      payload,
    }: {
      questionId: string;
      payload: Parameters<typeof examQuestionCorrectAnswersApi.update>[2];
    }) => examQuestionCorrectAnswersApi.update(examId, questionId, payload),
    onSuccess: (_data, variables) => {
      void queryClient.invalidateQueries({
        queryKey: examQuestionCorrectAnswerQueryKeys.detail(
          examId,
          variables.questionId
        ),
      });
    },
  });
}

export function useDeleteExamQuestionCorrectAnswer(examId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (questionId: string) =>
      examQuestionCorrectAnswersApi.remove(examId, questionId),
    onSuccess: (_data, questionId) => {
      void queryClient.invalidateQueries({
        queryKey: examQuestionCorrectAnswerQueryKeys.detail(
          examId,
          questionId
        ),
      });
    },
  });
}