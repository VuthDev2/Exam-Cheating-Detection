"use client";

import { AppShell } from "@/components/layout/app-shell";
import {
  NAV_GROUPS,
  WORKSPACE_LABELS,
} from "@/components/layout/navigation";

export function StudentLayout({ children }: { children: React.ReactNode }) {
  return (
    <AppShell
      navGroups={NAV_GROUPS.student}
      workspaceLabel={WORKSPACE_LABELS.student}
      role="student"
    >
      {children}
    </AppShell>
  );
}
