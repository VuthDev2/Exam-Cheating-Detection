"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { usersApi, type ListUsersParams } from "@/lib/api";

export const USERS_PAGE_SIZE = 10;

export const usersQueryKeys = {
  all: ["admin", "users"] as const,
  list: (params: ListUsersParams) =>
    ["admin", "users", "list", params] as const,
  detail: (id: string) => ["admin", "users", "detail", id] as const,
};

export function useUsersList(params: {
  page: number;
  role?: ListUsersParams["role"];
  status?: ListUsersParams["status"];
}) {
  const { page, role, status } = params;
  const queryParams: ListUsersParams = {
    limit: USERS_PAGE_SIZE + 1,
    offset: (page - 1) * USERS_PAGE_SIZE,
    role,
    status,
  };

  return useQuery({
    queryKey: usersQueryKeys.list(queryParams),
    queryFn: async () => {
      const rows = await usersApi.list(queryParams);
      return {
        items: rows.slice(0, USERS_PAGE_SIZE),
        hasNext: rows.length > USERS_PAGE_SIZE,
      };
    },
    placeholderData: keepPreviousData,
  });
}

export function useUser(id: string | undefined) {
  return useQuery({
    queryKey: usersQueryKeys.detail(id ?? ""),
    queryFn: () => usersApi.get(id as string),
    enabled: Boolean(id),
  });
}
