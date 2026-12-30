"use client";

import { AppShell } from "@/components/layout/app-shell";
import {
  NAV_GROUPS,
  WORKSPACE_LABELS,
} from "@/components/layout/navigation";

export function AdminLayout({ children }: { children: React.ReactNode }) {
  return (
    <AppShell
      navGroups={NAV_GROUPS.administrator}
      workspaceLabel={WORKSPACE_LABELS.administrator}
      role="administrator"
      horizontalNav
    >
      {children}
    </AppShell>
  );
}
