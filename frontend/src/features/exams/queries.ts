"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { examsApi, type ListExamsParams } from "@/lib/api";

export const EXAMS_PAGE_SIZE = 10;

export const examsQueryKeys = {
  all: ["admin", "exams"] as const,
  list: (params: ListExamsParams) =>
    ["admin", "exams", "list", params] as const,
  detail: (id: string) => ["admin", "exams", "detail", id] as const,
};

export function useExamsList(params: {
  page: number;
  status?: ListExamsParams["status"];
}) {
  const { page, status } = params;
  const queryParams: ListExamsParams = {
    limit: EXAMS_PAGE_SIZE,
    offset: (page - 1) * EXAMS_PAGE_SIZE,
    status,
  };

  return useQuery({
    queryKey: examsQueryKeys.list(queryParams),
    queryFn: () => examsApi.list(queryParams),
    placeholderData: keepPreviousData,
  });
}

export function useExam(id: string | undefined) {
  return useQuery({
    queryKey: examsQueryKeys.detail(id ?? ""),
    queryFn: () => examsApi.get(id as string),
    enabled: Boolean(id),
  });
}
