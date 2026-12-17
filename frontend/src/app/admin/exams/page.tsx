import type { Metadata } from "next";
import { ExamsManagement } from "@/features/exams/exams-management";

export const metadata: Metadata = { title: "Exams" };

export default function ExamsPage() {
  return <ExamsManagement />;
}
