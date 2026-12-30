"use client";

import { useQuery } from "@tanstack/react-query";
import { retentionApi } from "@/lib/api";

export const retentionQueryKeys = {
  all: ["admin", "retention"] as const,
  list: () => [...retentionQueryKeys.all, "list"] as const,
};

export function useRetentionPolicies() {
  return useQuery({
    queryKey: retentionQueryKeys.list(),
    queryFn: () => retentionApi.list(),
  });
}
