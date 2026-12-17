"use client";

import {
  Activity,
  CalendarClock,
  ClipboardList,
  History,
  LayoutDashboard,
  MessageSquareCheck,
} from "lucide-react";
import { AppShell, type NavItem } from "@/components/layout/app-shell";

const navItems: NavItem[] = [
  { label: "Dashboard", href: "/supervisor/dashboard", icon: LayoutDashboard },
  { label: "Assigned exams", href: "/supervisor/exams", icon: ClipboardList },
  { label: "Exam sessions", href: "/supervisor/sessions", icon: CalendarClock },
  { label: "Live monitoring", href: "/supervisor/monitoring", icon: Activity },
  { label: "Reviews", href: "/supervisor/reviews", icon: MessageSquareCheck },
  { label: "History", href: "/supervisor/history", icon: History },
];

export function SupervisorLayout({ children }: { children: React.ReactNode }) {
  return (
    <AppShell navItems={navItems} workspaceLabel="Supervisor">
      {children}
    </AppShell>
  );
}
