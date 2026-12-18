"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Info, RefreshCw } from "lucide-react";
import { PageHeader } from "@/components/ui/page-header";
import { Button } from "@/components/ui/button";
import { MetricCard } from "@/features/dashboard/metric-card";
import { RecentExams } from "@/features/dashboard/recent-exams";
import { RecentSessions } from "@/features/dashboard/recent-sessions";
import {
  dashboardQueryKeys,
  useDashboardUsers,
  useExamCount,
  useExamSessionsOverview,
} from "@/features/dashboard/queries";

const USERS_LIMIT = 200;

export function AdminDashboard() {
  const queryClient = useQueryClient();
  const users = useDashboardUsers();
  const publishedExams = useExamCount("published");
  const draftExams = useExamCount("draft");
  const sessions = useExamSessionsOverview();

  const userCount =
    users.data === undefined
      ? null
      : users.data.length >= USERS_LIMIT
        ? `${USERS_LIMIT}+`
        : users.data.length;

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: dashboardQueryKeys.all });
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Dashboard"
        description="Platform overview for user accounts, exams, and exam sessions."
        actions={
          <Button variant="secondary" size="sm" onClick={refresh}>
            <RefreshCw className="mr-2 h-3.5 w-3.5" />
            Refresh
          </Button>
        }
      />

      <section aria-label="Overview metrics" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard
          label="Users"
          value={userCount}
          loading={users.isLoading}
          error={users.isError}
          hint={
            users.data && users.data.length >= USERS_LIMIT
              ? "User list is capped at 200 records"
              : undefined
          }
        />
        <MetricCard
          label="Published exams"
          value={publishedExams.data?.total ?? null}
          loading={publishedExams.isLoading}
          error={publishedExams.isError}
        />
        <MetricCard
          label="Draft exams"
          value={draftExams.data?.total ?? null}
          loading={draftExams.isLoading}
          error={draftExams.isError}
        />
        <MetricCard
          label="Exam sessions"
          value={sessions.data?.total ?? null}
          loading={sessions.isLoading}
          error={sessions.isError}
        />
      </section>

      <div
        role="note"
        className="flex items-start gap-3 rounded-xl border border-blue-100 bg-primary-soft/60 px-4 py-3 text-sm text-slate-600"
      >
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
        <p className="leading-6">
          Participant and monitoring totals are not shown on this overview.
          Open an exam session to view its participants, monitoring sessions,
          and events.
        </p>
      </div>

      <div className="grid gap-5 xl:grid-cols-2">
        <RecentSessions />
        <RecentExams />
      </div>
    </div>
  );
}
