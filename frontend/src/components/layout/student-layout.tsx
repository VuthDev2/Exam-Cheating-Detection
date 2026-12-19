"use client";

import {
  CalendarClock,
  History,
  LayoutDashboard,
  UserCircle,
} from "lucide-react";
import { AppShell, type NavItem } from "@/components/layout/app-shell";

const navItems: NavItem[] = [
  { label: "Dashboard", href: "/student/dashboard", icon: LayoutDashboard },
  { label: "My exams", href: "/student/exams", icon: CalendarClock },
  { label: "History", href: "/student/history", icon: History },
  { label: "Profile", href: "/student/profile", icon: UserCircle },
];

export function StudentLayout({ children }: { children: React.ReactNode }) {
  return (
    <AppShell
      navItems={navItems}
      workspaceLabel="Student portal"
      role="student"
    >
      {children}
    </AppShell>
  );
}
