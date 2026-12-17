import type { Metadata } from "next";
import { SupervisorDashboard } from "@/features/dashboard/supervisor-dashboard";

export const metadata: Metadata = { title: "Supervisor dashboard" };

export default function SupervisorDashboardPage() {
  return <SupervisorDashboard />;
}