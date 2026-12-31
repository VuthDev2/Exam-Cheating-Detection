"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { resultsApi } from "@/lib/api";

export const resultsQueryKeys = {
  all: ["results"] as const,
  pending: () => [...resultsQueryKeys.all, "pending"] as const,
  detail: (attemptId: string) =>
    [...resultsQueryKeys.all, "detail", attemptId] as const,
  publications: (attemptId: string) =>
    [...resultsQueryKeys.all, "publications", attemptId] as const,
  summary: () => [...resultsQueryKeys.all, "summary"] as const,
  myResults: () => [...resultsQueryKeys.all, "me"] as const,
  myResult: (attemptId: string) =>
    [...resultsQueryKeys.all, "me", attemptId] as const,
  myResultReview: (attemptId: string) =>
    [...resultsQueryKeys.all, "me", attemptId, "review"] as const,
};

export function useScoreSummary() {
  return useQuery({
    queryKey: resultsQueryKeys.summary(),
    queryFn: () => resultsApi.scoreSummary(),
  });
}

export function usePendingFinalization() {
  return useQuery({
    queryKey: resultsQueryKeys.pending(),
    queryFn: () => resultsApi.pendingFinalization(),
  });
}

export function useResult(attemptId: string | undefined) {
  return useQuery({
    queryKey: resultsQueryKeys.detail(attemptId ?? ""),
    queryFn: () => resultsApi.get(attemptId as string),
    enabled: Boolean(attemptId),
  });
}

export function usePublications(attemptId: string | undefined) {
  return useQuery({
    queryKey: resultsQueryKeys.publications(attemptId ?? ""),
    queryFn: () => resultsApi.publications(attemptId as string),
    enabled: Boolean(attemptId),
  });
}

export function useGradeAttempt() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (attemptId: string) => resultsApi.gradeAttempt(attemptId),
    onSuccess: (_data, attemptId) => {
      void queryClient.invalidateQueries({
        queryKey: resultsQueryKeys.detail(attemptId),
      });
      void queryClient.invalidateQueries({
        queryKey: resultsQueryKeys.pending(),
      });
      void queryClient.invalidateQueries({
        queryKey: ["manual-grading", attemptId],
      });
    },
  });
}

export function useFinalizeResult() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (attemptId: string) => resultsApi.finalize(attemptId),
    onSuccess: (_data, attemptId) => {
      void queryClient.invalidateQueries({
        queryKey: resultsQueryKeys.detail(attemptId),
      });
      void queryClient.invalidateQueries({
        queryKey: resultsQueryKeys.pending(),
      });
    },
  });
}

export function usePublishResult() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (attemptId: string) => resultsApi.publish(attemptId),
    onSuccess: (_data, attemptId) => {
      void queryClient.invalidateQueries({
        queryKey: resultsQueryKeys.detail(attemptId),
      });
      void queryClient.invalidateQueries({
        queryKey: resultsQueryKeys.publications(attemptId),
      });
      void queryClient.invalidateQueries({
        queryKey: resultsQueryKeys.pending(),
      });
      void queryClient.invalidateQueries({
        queryKey: resultsQueryKeys.summary(),
      });
    },
  });
}

export function useMyResults() {
  return useQuery({
    queryKey: resultsQueryKeys.myResults(),
    queryFn: () => resultsApi.myResults(),
  });
}

export function useMyResult(attemptId: string | undefined) {
  return useQuery({
    queryKey: resultsQueryKeys.myResult(attemptId ?? ""),
    queryFn: () => resultsApi.myResult(attemptId as string),
    enabled: Boolean(attemptId),
  });
}

export function useMyResultReview(attemptId: string | undefined) {
  return useQuery({
    queryKey: resultsQueryKeys.myResultReview(attemptId ?? ""),
    queryFn: () => resultsApi.myResultReview(attemptId as string),
    enabled: Boolean(attemptId),
    retry: false,
  });
}