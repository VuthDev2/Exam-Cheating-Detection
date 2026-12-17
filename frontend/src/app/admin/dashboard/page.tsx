import type { Metadata } from "next";
import { AdminDashboard } from "@/features/dashboard/admin-dashboard";

export const metadata: Metadata = { title: "Administrator dashboard" };

export default function AdministratorDashboardPage() {
  return <AdminDashboard />;
}
