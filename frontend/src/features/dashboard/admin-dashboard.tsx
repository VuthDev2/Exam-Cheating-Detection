"use client";

import { useQueryClient } from "@tanstack/react-query";
import {
  CalendarClock,
  FileCheck2,
  FilePenLine,
  RefreshCw,
  Users,
} from "lucide-react";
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
        description="Review account totals, exam status, and exam sessions."
        actions={
          <Button
            variant="ghost"
            size="icon"
            onClick={refresh}
            aria-label="Refresh"
            title="Refresh"
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
          </Button>
        }
      />

      <section
        aria-label="Overview metrics"
        className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4"
      >
        <MetricCard
          label="Users"
          value={userCount}
          loading={users.isLoading}
          error={users.isError}
          icon={Users}
          href="/admin/users"
          hint={
            users.data && users.data.length >= USERS_LIMIT
              ? "User list is capped at 200 records"
              : "Accounts across all roles"
          }
        />
        <MetricCard
          label="Published exams"
          value={publishedExams.data?.total ?? null}
          loading={publishedExams.isLoading}
          error={publishedExams.isError}
          icon={FileCheck2}
          href="/admin/exams"
          hint="Available for scheduling"
        />
        <MetricCard
          label="Draft exams"
          value={draftExams.data?.total ?? null}
          loading={draftExams.isLoading}
          error={draftExams.isError}
          icon={FilePenLine}
          href="/admin/exams"
          hint="Not yet published"
        />
        <MetricCard
          label="Exam sessions"
          value={sessions.data?.total ?? null}
          loading={sessions.isLoading}
          error={sessions.isError}
          icon={CalendarClock}
          href="/admin/exam-sessions"
          hint="Scheduled and recorded sessions"
        />
      </section>

      <div className="grid gap-5 xl:grid-cols-2">
        <RecentSessions />
        <RecentExams />
      </div>
    </div>
  );
}
