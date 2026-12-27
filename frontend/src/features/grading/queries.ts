"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { manualGradingApi } from "@/lib/api";
import type { ManualGradingSummary } from "@/types";

export const manualGradingQueryKeys = {
  all: ["manual-grading"] as const,
  detail: (attemptId: string) =>
    [...manualGradingQueryKeys.all, attemptId] as const,
};

export function useManualGrading(attemptId: string | undefined) {
  return useQuery<ManualGradingSummary>({
    queryKey: manualGradingQueryKeys.detail(attemptId ?? ""),
    queryFn: () => manualGradingApi.get(attemptId as string),
    enabled: Boolean(attemptId),
  });
}

export function useSaveManualGrade(attemptId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: {
      questionId: string;
      awarded_marks: number;
      feedback: string | null;
    }) =>
      manualGradingApi.save(attemptId, payload.questionId, {
        awarded_marks: payload.awarded_marks,
        feedback: payload.feedback,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: manualGradingQueryKeys.detail(attemptId),
      });
    },
  });
}