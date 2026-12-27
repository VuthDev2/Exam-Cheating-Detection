"use client";

import { useAuth } from "@/features/auth/auth-context";
import { ROLE_LABELS } from "@/lib/permissions";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { DetailItem, DetailList } from "@/components/ui/detail-list";
import { StatusBadge } from "@/components/ui/status-badge";
import { PageHeader } from "@/components/ui/page-header";
import { LoadingState } from "@/components/feedback/loading-state";
import { formatDateTime } from "@/lib/format";
import { studentSurfaceClass } from "@/features/student/student-ui";
import { CalendarDays, ShieldCheck, UserCircle2 } from "lucide-react";

export function StudentProfile() {
  const { user, status } = useAuth();

  if (status === "authenticating" || !user) {
    return <LoadingState label="Loading your profile…" />;
  }

  const initials = user.full_name
    .split(" ")
    .filter(Boolean)
    .map((part) => part[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();
  const isActive = user.status === "active";

  return (
    <div className="space-y-8">
      <PageHeader
        title="Profile"
        description="Your student account information. This page is read-only."
      />

      <div className="w-full space-y-6">
        <section
          aria-labelledby="identity-title"
          className={studentSurfaceClass}
        >
          <div className="flex flex-col gap-5 p-5 sm:flex-row sm:items-center sm:p-6">
            <Avatar className="h-16 w-16 ring-1 ring-inset ring-border">
              <AvatarFallback className="bg-primary-soft text-lg font-semibold text-primary">
                {initials || "ST"}
              </AvatarFallback>
            </Avatar>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <h2
                  id="identity-title"
                  className="break-words text-xl font-semibold tracking-tight text-foreground"
                >
                  {user.full_name}
                </h2>
                <StatusBadge tone={isActive ? "success" : "warning"}>
                  {isActive ? "Active" : "Disabled"}
                </StatusBadge>
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <StatusBadge tone="neutral" dot={false}>
                  {ROLE_LABELS[user.role] ?? user.role}
                </StatusBadge>
              </div>
            </div>
          </div>
        </section>

        <section aria-labelledby="details-title" className={studentSurfaceClass}>
          <div className="border-b border-border px-5 py-4 sm:px-6">
            <div className="flex items-center gap-2">
              <UserCircle2
                className="h-4 w-4 text-primary"
                aria-hidden="true"
              />
              <h2
                id="details-title"
                className="text-section-title text-foreground"
              >
                Account details
              </h2>
            </div>
            <p className="mt-0.5 text-description text-secondary">
              Your identity record, managed by your institution.
            </p>
          </div>
          <div className="p-5 sm:p-6">
            <DetailList>
              <DetailItem label="Full name">{user.full_name}</DetailItem>
              <DetailItem label="Email address">{user.email}</DetailItem>
              <DetailItem label="Account ID" mono>
                {user.id}
              </DetailItem>
              <DetailItem label="Role">
                {ROLE_LABELS[user.role] ?? user.role}
              </DetailItem>
              <DetailItem label="Status">
                <StatusBadge tone={isActive ? "success" : "warning"}>
                  {isActive ? "Active" : "Disabled"}
                </StatusBadge>
              </DetailItem>
              {user.created_at && (
                <DetailItem label="Account created">
                  <span className="inline-flex items-center gap-1.5">
                    <CalendarDays
                      className="h-3.5 w-3.5 text-secondary"
                      aria-hidden="true"
                    />
                    {formatDateTime(user.created_at)}
                  </span>
                </DetailItem>
              )}
              {user.updated_at && (
                <DetailItem label="Last updated">
                  <span className="inline-flex items-center gap-1.5">
                    <CalendarDays
                      className="h-3.5 w-3.5 text-secondary"
                      aria-hidden="true"
                    />
                    {formatDateTime(user.updated_at)}
                  </span>
                </DetailItem>
              )}
            </DetailList>
          </div>
        </section>

        <section aria-labelledby="access-title" className={studentSurfaceClass}>
          <div className="border-b border-border px-5 py-4 sm:px-6">
            <div className="flex items-center gap-2">
              <ShieldCheck
                className="h-4 w-4 text-primary"
                aria-hidden="true"
              />
              <h2
                id="access-title"
                className="text-section-title text-foreground"
              >
                Account access
              </h2>
            </div>
            <p className="mt-0.5 text-description text-secondary">
              Role and access level for this account.
            </p>
          </div>
          <div className="space-y-3 p-5 text-sm leading-6 text-secondary sm:p-6">
            <p>
              Your institution manages this account. Profile editing, password
              changes, and other account settings are not available in this
              version of the student portal.
            </p>
            <p className="text-xs leading-5 text-secondary">
              Contact your administrator if your name, email, role, or account
              status is incorrect.
            </p>
            <ul className="space-y-1.5 text-xs text-secondary">
              <li>
                Account role: {ROLE_LABELS[user.role] ?? user.role}.
              </li>
              <li>
                Account status: {isActive ? "Active" : "Disabled"}.
              </li>
              <li>
                Academic details are managed by your institution and are not
                editable here.
              </li>
            </ul>
          </div>
        </section>
      </div>
    </div>
  );
}

export { StudentProfile as StudentProfilePage };
