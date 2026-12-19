"use client";

import { useAuth } from "@/features/auth/auth-context";
import { ROLE_LABELS } from "@/lib/permissions";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { DetailItem, DetailList } from "@/components/ui/detail-list";
import { StatusBadge } from "@/components/ui/status-badge";
import { AlertMessage } from "@/components/feedback/alert-message";
import { PageHeader } from "@/components/ui/page-header";
import { LoadingState } from "@/components/feedback/loading-state";
import { formatDateTime } from "@/lib/format";

export function StudentProfile() {
  const { user, status } = useAuth();

  if (status === "authenticating" || !user) {
    return <LoadingState label="Loading profile…" />;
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
    <div className="space-y-6">
      <PageHeader
        title="Profile"
        description="Your student account information. This page is read-only."
      />

      <div className="grid gap-5 xl:grid-cols-[1.2fr_0.8fr]">
        <Card>
          <CardHeader className="flex flex-row items-center gap-3.5">
            <Avatar className="h-11 w-11 ring-0">
              <AvatarFallback className="bg-primary-soft text-sm text-primary">
                {initials || "ST"}
              </AvatarFallback>
            </Avatar>
            <div className="min-w-0">
              <CardTitle>{user.full_name}</CardTitle>
              <CardDescription className="truncate">{user.email}</CardDescription>
            </div>
          </CardHeader>
          <CardContent>
            <DetailList>
              <DetailItem label="Full name">{user.full_name}</DetailItem>
              <DetailItem label="Email">{user.email}</DetailItem>
              <DetailItem label="Account role">
                <StatusBadge tone="neutral" dot={false}>
                  {ROLE_LABELS[user.role] ?? user.role}
                </StatusBadge>
              </DetailItem>
              <DetailItem label="Account status">
                <StatusBadge tone={isActive ? "success" : "warning"}>
                  {isActive ? "Active" : "Disabled"}
                </StatusBadge>
              </DetailItem>
              <DetailItem label="User ID" mono wide>
                {user.id}
              </DetailItem>
              {user.created_at && (
                <DetailItem label="Account created">
                  {formatDateTime(user.created_at)}
                </DetailItem>
              )}
              {user.updated_at && (
                <DetailItem label="Last updated">
                  {formatDateTime(user.updated_at)}
                </DetailItem>
              )}
            </DetailList>
          </CardContent>
        </Card>

        <Card className="h-fit">
          <CardHeader>
            <CardTitle>Account access</CardTitle>
            <CardDescription>
              What you can change from the student portal.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <AlertMessage>
              Your institution manages this account. Profile editing, password
              changes, and other account settings are not available in this
              version.
            </AlertMessage>
            <p className="text-xs leading-5 text-secondary">
              Contact your administrator if your name, email, or account status
              is incorrect.
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

export { StudentProfile as StudentProfilePage };
