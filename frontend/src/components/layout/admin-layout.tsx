"use client";

import {
  Activity,
  CalendarClock,
  ClipboardList,
  LayoutDashboard,
  MessageSquareCheck,
  Users,
} from "lucide-react";
import { AppShell, type NavItem } from "@/components/layout/app-shell";

const navItems: NavItem[] = [
  { label: "Dashboard", href: "/admin/dashboard", icon: LayoutDashboard },
  { label: "Users", href: "/admin/users", icon: Users },
  { label: "Exams", href: "/admin/exams", icon: ClipboardList },
  { label: "Exam sessions", href: "/admin/exam-sessions", icon: CalendarClock },
  { label: "Monitoring", href: "/admin/monitoring", icon: Activity },
  { label: "Event review", href: "/admin/events", icon: MessageSquareCheck },
];

export function AdminLayout({ children }: { children: React.ReactNode }) {
  return (
    <AppShell
      navItems={navItems}
      workspaceLabel="Administration"
      role="administrator"
    >
      {children}
    </AppShell>
  );
}
