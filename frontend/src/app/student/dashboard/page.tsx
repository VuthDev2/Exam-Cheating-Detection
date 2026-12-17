import type { Metadata } from "next";
import { StudentDashboard } from "@/features/dashboard/student-dashboard";

export const metadata: Metadata = { title: "Student dashboard" };

export default function StudentDashboardPage() {
  return <StudentDashboard />;
}