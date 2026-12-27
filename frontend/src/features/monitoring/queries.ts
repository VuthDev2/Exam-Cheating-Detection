"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  examSessionsApi,
  monitoringApi,
  type ListMonitoringEventsParams,
} from "@/lib/api";
import type {
  ExamSession,
  MonitoringEvent,
  MonitoringEventType,
  MonitoringSession,
  SupervisorReview,
} from "@/types";

export const MONITORING_PAGE_SIZE = 10;
export const EVENTS_PAGE_SIZE = 10;
export const MONITORING_EXAM_OPTIONS_LIMIT = 100;

export const monitoringQueryKeys = {
  all: ["admin", "monitoring"] as const,
  examSessionOptions: ["admin", "monitoring", "exam-session-options"] as const,
  sessions: (
    examSessionId: string,
    params: { limit: number; offset: number }
  ) => ["admin", "monitoring", "sessions", examSessionId, params] as const,
  session: (id: string) =>
    ["admin", "monitoring", "session", id] as const,
  sessionOptions: (examSessionId: string) =>
    ["admin", "monitoring", "session-options", examSessionId] as const,
  events: (
    monitoringSessionId: string,
    params: ListMonitoringEventsParams
  ) =>
    ["admin", "monitoring", "events", monitoringSessionId, params] as const,
  recentEvents: (monitoringSessionId: string) =>
    ["admin", "monitoring", "events", "recent", monitoringSessionId] as const,
  reviews: (monitoringSessionId: string) =>
    ["admin", "monitoring", "reviews", monitoringSessionId] as const,
};

export function useMonitoringExamSessionOptions() {
  return useQuery<{ items: ExamSession[]; total: number }>({
    queryKey: monitoringQueryKeys.examSessionOptions,
    queryFn: async () => {
      // The backend orders exam sessions by created_at ascending. Load the
      // newest 100 for the selector and keep the real total.
      const first = await examSessionsApi.list({ limit: 1, offset: 0 });
      if (first.total === 0) return { items: [], total: 0 };
      const offset = Math.max(
        0,
        first.total - MONITORING_EXAM_OPTIONS_LIMIT
      );
      const latest = await examSessionsApi.list({
        limit: MONITORING_EXAM_OPTIONS_LIMIT,
        offset,
      });
      return {
        items: [...latest.items].reverse(),
        total: first.total,
      };
    },
  });
}

export function useMonitoringSessions(
  examSessionId: string | undefined,
  page: number
) {
  const params = {
    limit: MONITORING_PAGE_SIZE,
    offset: (page - 1) * MONITORING_PAGE_SIZE,
  };
  return useQuery({
    queryKey: monitoringQueryKeys.sessions(examSessionId ?? "", params),
    queryFn: () =>
      monitoringApi.listForExamSession(examSessionId as string, params),
    enabled: Boolean(examSessionId),
    placeholderData: keepPreviousData,
  });
}

export function useMonitoringSession(id: string | undefined) {
  return useQuery<MonitoringSession>({
    queryKey: monitoringQueryKeys.session(id ?? ""),
    queryFn: () => monitoringApi.get(id as string),
    enabled: Boolean(id),
  });
}

export function useMonitoringSessionOptions(
  examSessionId: string | undefined
) {
  return useQuery<{ items: MonitoringSession[]; total: number }>({
    queryKey: monitoringQueryKeys.sessionOptions(examSessionId ?? ""),
    queryFn: async () => {
      const items: MonitoringSession[] = [];
      let offset = 0;
      let total = 0;
      do {
        const page = await monitoringApi.listForExamSession(
          examSessionId as string,
          { limit: 100, offset }
        );
        total = page.total;
        items.push(...page.items);
        if (page.items.length === 0) break;
        offset += page.items.length;
      } while (offset < total);
      return { items: [...items].reverse(), total };
    },
    enabled: Boolean(examSessionId),
  });
}

export function useMonitoringEvents(
  monitoringSessionId: string | undefined,
  params: {
    page: number;
    eventType?: MonitoringEventType;
    reviewStatus?: ListMonitoringEventsParams["review_status"];
    prioritizeUnreviewed?: boolean;
  }
) {
  const queryParams: ListMonitoringEventsParams = {
    limit: EVENTS_PAGE_SIZE,
    offset: (params.page - 1) * EVENTS_PAGE_SIZE,
    event_type: params.eventType,
    review_status: params.reviewStatus,
    prioritize_unreviewed: params.prioritizeUnreviewed,
  };
  return useQuery({
    queryKey: monitoringQueryKeys.events(
      monitoringSessionId ?? "",
      queryParams
    ),
    queryFn: () =>
      monitoringApi.listEvents(monitoringSessionId as string, queryParams),
    enabled: Boolean(monitoringSessionId),
    placeholderData: keepPreviousData,
  });
}

export function useRecentMonitoringEvents(
  monitoringSessionId: string | undefined,
  limit = 5
) {
  return useQuery<MonitoringEvent[]>({
    queryKey: monitoringQueryKeys.recentEvents(monitoringSessionId ?? ""),
    queryFn: async () => {
      const first = await monitoringApi.listEvents(
        monitoringSessionId as string,
        { limit: 1, offset: 0 }
      );
      if (first.total === 0) return [];
      const offset = Math.max(0, first.total - limit);
      const latest = await monitoringApi.listEvents(
        monitoringSessionId as string,
        { limit, offset }
      );
      return [...latest.items].reverse();
    },
    enabled: Boolean(monitoringSessionId),
  });
}

export const studentMonitoringQueryKeys = {
  all: ["student", "monitoring"] as const,
  list: (params: { limit: number; offset: number }) =>
    ["student", "monitoring", "list", params] as const,
  session: (id: string) => ["student", "monitoring", "session", id] as const,
};

export function useStudentMonitoringSessions(params: {
  page: number;
  pageSize?: number;
}) {
  const pageSize = params.pageSize ?? MONITORING_PAGE_SIZE;
  const queryParams = {
    limit: pageSize,
    offset: (params.page - 1) * pageSize,
  };
  return useQuery({
    queryKey: studentMonitoringQueryKeys.list(queryParams),
    queryFn: () => monitoringApi.listMine(queryParams),
    placeholderData: keepPreviousData,
  });
}

export function useMonitoringReviews(monitoringSessionId: string | undefined) {
  return useQuery<{ items: SupervisorReview[]; total: number }>({
    queryKey: monitoringQueryKeys.reviews(monitoringSessionId ?? ""),
    queryFn: async () => {
      const items: SupervisorReview[] = [];
      let offset = 0;
      let total = 0;
      do {
        const page = await monitoringApi.listReviews(
          monitoringSessionId as string,
          { limit: 100, offset }
        );
        total = page.total;
        items.push(...page.items);
        if (page.items.length === 0) break;
        offset += page.items.length;
      } while (offset < total);
      return { items, total };
    },
    enabled: Boolean(monitoringSessionId),
  });
}
