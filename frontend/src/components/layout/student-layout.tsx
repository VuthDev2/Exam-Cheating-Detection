"use client";

import { StudentShell } from "@/components/layout/student-shell";

export function StudentLayout({ children }: { children: React.ReactNode }) {
  return <StudentShell>{children}</StudentShell>;
}
