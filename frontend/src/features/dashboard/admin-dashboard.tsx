"use client";

import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  ArrowRight,
  Award,
  CalendarClock,
  FileCheck2,
  FilePenLine,
  Plus,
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
        description="Manage exams, schedule sessions, monitor students, and publish results."
        actions={
          <div className="flex items-center gap-2">
            <Button asChild size="sm">
              <Link href="/admin/exams">
                <Plus className="mr-1.5 h-4 w-4" aria-hidden="true" />
                New exam
              </Link>
            </Button>
            <Button
              variant="ghost"
              size="icon"
              onClick={refresh}
              aria-label="Refresh"
              title="Refresh"
            >
              <RefreshCw className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
        }
      />

      <section
        aria-label="Exam workflow shortcuts"
        className="rounded-xl border border-border bg-surface p-4 shadow-subtle"
      >
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-secondary">
            Exam workflow
          </h2>
          <span className="text-xs text-secondary">
            Author → Schedule → Proctor → Grade
          </span>
        </div>
        <div className="grid gap-2.5 sm:grid-cols-2 xl:grid-cols-4">
          <Link
            href="/admin/exams"
            className="group flex items-center justify-between rounded-lg border border-border bg-background/60 px-3.5 py-2.5 text-sm transition-colors hover:border-primary/40 hover:bg-primary-soft/20"
          >
            <div className="flex items-center gap-2.5">
              <span className="flex h-7 w-7 items-center justify-center rounded-md bg-primary-soft text-xs font-semibold text-primary">
                1
              </span>
              <div>
                <p className="font-medium text-foreground">Create &amp; author</p>
                <p className="text-xs text-secondary">Add questions &amp; publish</p>
              </div>
            </div>
            <ArrowRight className="h-4 w-4 text-secondary transition-transform group-hover:translate-x-0.5 group-hover:text-primary" aria-hidden="true" />
          </Link>
          <Link
            href="/admin/exam-sessions"
            className="group flex items-center justify-between rounded-lg border border-border bg-background/60 px-3.5 py-2.5 text-sm transition-colors hover:border-primary/40 hover:bg-primary-soft/20"
          >
            <div className="flex items-center gap-2.5">
              <span className="flex h-7 w-7 items-center justify-center rounded-md bg-primary-soft text-xs font-semibold text-primary">
                2
              </span>
              <div>
                <p className="font-medium text-foreground">Schedule session</p>
                <p className="text-xs text-secondary">Assign students &amp; link</p>
              </div>
            </div>
            <ArrowRight className="h-4 w-4 text-secondary transition-transform group-hover:translate-x-0.5 group-hover:text-primary" aria-hidden="true" />
          </Link>
          <Link
            href="/admin/monitoring"
            className="group flex items-center justify-between rounded-lg border border-border bg-background/60 px-3.5 py-2.5 text-sm transition-colors hover:border-primary/40 hover:bg-primary-soft/20"
          >
            <div className="flex items-center gap-2.5">
              <span className="flex h-7 w-7 items-center justify-center rounded-md bg-primary-soft text-xs font-semibold text-primary">
                3
              </span>
              <div>
                <p className="font-medium text-foreground">Live proctoring</p>
                <p className="text-xs text-secondary">Monitor &amp; review alerts</p>
              </div>
            </div>
            <Activity className="h-4 w-4 text-secondary transition-colors group-hover:text-primary" aria-hidden="true" />
          </Link>
          <Link
            href="/admin/results"
            className="group flex items-center justify-between rounded-lg border border-border bg-background/60 px-3.5 py-2.5 text-sm transition-colors hover:border-primary/40 hover:bg-primary-soft/20"
          >
            <div className="flex items-center gap-2.5">
              <span className="flex h-7 w-7 items-center justify-center rounded-md bg-primary-soft text-xs font-semibold text-primary">
                4
              </span>
              <div>
                <p className="font-medium text-foreground">Grade &amp; publish</p>
                <p className="text-xs text-secondary">Finalize student results</p>
              </div>
            </div>
            <Award className="h-4 w-4 text-secondary transition-colors group-hover:text-primary" aria-hidden="true" />
          </Link>
        </div>
      </section>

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
