import type { Metadata } from "next";
import { RetentionManagement } from "@/features/retention/retention-management";

export const metadata: Metadata = { title: "Retention policies" };

export default function RetentionPoliciesPage() {
  return <RetentionManagement />;
}
