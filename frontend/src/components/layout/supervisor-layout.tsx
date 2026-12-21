"use client";

import { AppShell } from "@/components/layout/app-shell";
import {
  NAV_GROUPS,
  WORKSPACE_LABELS,
} from "@/components/layout/navigation";

export function SupervisorLayout({ children }: { children: React.ReactNode }) {
  return (
    <AppShell
      navGroups={NAV_GROUPS.supervisor}
      workspaceLabel={WORKSPACE_LABELS.supervisor}
      role="supervisor"
    >
      {children}
    </AppShell>
  );
}
