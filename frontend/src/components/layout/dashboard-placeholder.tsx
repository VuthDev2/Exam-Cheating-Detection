"use client";

import { CheckCircle2, Circle } from "lucide-react";
import { useAuth } from "@/features/auth/auth-context";
import { ROLE_LABELS } from "@/lib/permissions";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { Badge } from "@/components/ui/badge";

interface DashboardPlaceholderProps {
  roleLabel: string;
  description: string;
  modules: string[];
}

export function DashboardPlaceholder({
  roleLabel,
  description,
  modules,
}: DashboardPlaceholderProps) {
  const { user } = useAuth();

  return (
    <div className="space-y-6">
      <PageHeader
        title={`${roleLabel} dashboard`}
        description={description}
      />

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Workspace status</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex items-start gap-3">
              <CheckCircle2 className="mt-0.5 h-4 w-4 text-success" />
              <div>
                <p className="text-sm font-medium text-foreground">
                  Frontend foundation is ready
                </p>
                <p className="text-sm text-secondary">
                  Layouts, navigation, shared components, and the API client
                  are in place.
                </p>
              </div>
            </div>
            <div className="flex items-start gap-3">
              <Circle className="mt-0.5 h-4 w-4 text-secondary" />
              <div>
                <p className="text-sm font-medium text-foreground">
                  Operational pages are not built yet
                </p>
                <p className="text-sm text-secondary">
                  This dashboard does not show live statistics. Operational
                  data will be added in later phases.
                </p>
              </div>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Your account</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {user ? (
              <>
                <p className="text-sm font-medium text-foreground">
                  {user.full_name}
                </p>
                <p className="text-sm text-secondary">{user.email}</p>
                <Badge variant="primary">
                  {ROLE_LABELS[user.role]}
                </Badge>
              </>
            ) : (
              <p className="text-sm text-secondary">No active session.</p>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Planned modules</CardTitle>
        </CardHeader>
        <CardContent>
          <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {modules.map((module) => (
              <li
                key={module}
                className="flex items-center gap-2 rounded-md border border-border bg-background px-3 py-2 text-sm text-secondary"
              >
                <Circle className="h-3.5 w-3.5" />
                {module}
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>
    </div>
  );
}
