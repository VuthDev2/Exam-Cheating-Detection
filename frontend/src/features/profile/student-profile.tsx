"use client";

import { useAuth } from "@/features/auth/auth-context";
import { ROLE_LABELS } from "@/lib/permissions";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { LoadingState } from "@/components/feedback/loading-state";

export function StudentProfile() {
  const { user, status } = useAuth();

  if (status === "authenticating" || !user) {
    return <LoadingState label="Loading profile…" />;
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Profile"
        description="Your account information."
      />

      <Card>
        <CardHeader className="flex flex-row items-center gap-3">
          <Avatar className="h-11 w-11 ring-0">
            <AvatarFallback>
              {user.full_name
                .split(" ")
                .map((part) => part[0])
                .slice(0, 2)
                .join("")
                .toUpperCase()}
            </AvatarFallback>
          </Avatar>
          <div>
            <CardTitle>{user.full_name}</CardTitle>
            <p className="text-sm text-secondary">{user.email}</p>
          </div>
        </CardHeader>
        <CardContent>
          <dl className="grid gap-x-8 gap-y-5 sm:grid-cols-2">
            <div>
              <dt className="text-sm text-secondary">Name</dt>
              <dd className="mt-1 text-sm text-foreground">{user.full_name}</dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Email</dt>
              <dd className="mt-1 text-sm text-foreground">{user.email}</dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Role</dt>
              <dd className="mt-1 text-sm text-foreground">
                {ROLE_LABELS[user.role] ?? user.role}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-secondary">Status</dt>
              <dd className="mt-1 text-sm capitalize text-foreground">
                {user.status}
              </dd>
            </div>
          </dl>
          <p className="mt-4 text-sm text-secondary">
            Profile editing, password changes, and account management are not
            available in this version.
          </p>
        </CardContent>
      </Card>
    </div>
  );
}

export { StudentProfile as StudentProfilePage };
