"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { questionBankApi } from "@/lib/api";
import type { QuestionBankItem, QuestionBankItemCreateInput } from "@/types";

export const questionBankQueryKeys = {
  all: ["question-bank"] as const,
  list: () => [...questionBankQueryKeys.all, "list"] as const,
};

export function useQuestionBank() {
  return useQuery<QuestionBankItem[]>({
    queryKey: questionBankQueryKeys.list(),
    queryFn: () => questionBankApi.list(),
  });
}

export function useCreateQuestionBankItem() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: QuestionBankItemCreateInput) =>
      questionBankApi.create(payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: questionBankQueryKeys.list(),
      });
    },
  });
}

export function useAddQuestionBankItemsToExam(examId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (itemIds: string[]) =>
      questionBankApi.addToExam(examId, itemIds),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: ["admin", "exams", examId, "questions"],
      });
    },
  });
}

export function useDeleteQuestionBankItem() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (itemId: string) => questionBankApi.remove(itemId),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: questionBankQueryKeys.list(),
      });
    },
  });
}
