"use client";

import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  ArrowUpRight,
  CalendarClock,
  ClipboardList,
  FilePenLine,
  FileCheck2,
  RefreshCw,
  Users,
} from "lucide-react";
import { PageHeader } from "@/components/ui/page-header";
import { Button } from "@/components/ui/button";
import { AlertMessage } from "@/components/feedback/alert-message";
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

const SHORTCUTS = [
  {
    label: "Manage users",
    description: "Create accounts and control access.",
    href: "/admin/users",
    icon: Users,
  },
  {
    label: "Manage exams",
    description: "Draft, publish, and archive exams.",
    href: "/admin/exams",
    icon: ClipboardList,
  },
  {
    label: "Schedule sessions",
    description: "Plan sessions and assign students.",
    href: "/admin/exam-sessions",
    icon: CalendarClock,
  },
  {
    label: "Inspect monitoring",
    description: "Review persisted state and events.",
    href: "/admin/monitoring",
    icon: Activity,
  },
];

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
        description="Welcome back. Review platform activity and move quickly to the records that need attention."
        actions={
          <Button variant="secondary" onClick={refresh}>
            <RefreshCw className="mr-2 h-4 w-4" aria-hidden="true" />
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
          icon={Users}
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
          hint="Available for scheduling"
        />
        <MetricCard
          label="Draft exams"
          value={draftExams.data?.total ?? null}
          loading={draftExams.isLoading}
          error={draftExams.isError}
          icon={FilePenLine}
          hint="Not yet published"
        />
        <MetricCard
          label="Exam sessions"
          value={sessions.data?.total ?? null}
          loading={sessions.isLoading}
          error={sessions.isError}
          icon={CalendarClock}
          hint="Scheduled and recorded sessions"
        />
      </section>

      <section aria-label="Management shortcuts">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-foreground">Quick actions</h2>
          <span className="text-xs text-secondary">Administration tools</span>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {SHORTCUTS.map((shortcut) => {
            const Icon = shortcut.icon;
            return (
              <Link
                key={shortcut.href}
                href={shortcut.href}
                className="group flex items-start gap-3 rounded-lg border border-border bg-surface p-4 shadow-card transition-colors hover:border-primary/40 hover:bg-primary-soft/30"
              >
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-border bg-slate-50 text-slate-500 transition-colors group-hover:border-primary/20 group-hover:bg-white group-hover:text-primary">
                  <Icon className="h-4 w-4" aria-hidden="true" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-center justify-between gap-2 text-sm font-medium text-foreground">
                    {shortcut.label}
                    <ArrowUpRight
                      aria-hidden="true"
                      className="h-3.5 w-3.5 shrink-0 text-slate-400 transition-colors group-hover:text-primary"
                    />
                  </span>
                  <span className="mt-0.5 block text-xs leading-5 text-secondary">
                    {shortcut.description}
                  </span>
                </span>
              </Link>
            );
          })}
        </div>
      </section>

      <AlertMessage title="Operational totals are shown where the data is available.">
        Participant and monitoring totals are not included in this overview.
        Open an exam session to view its participants, monitoring sessions, and
        events.
      </AlertMessage>

      <div className="grid gap-5">
        <RecentSessions />
        <RecentExams />
      </div>
    </div>
  );
}
