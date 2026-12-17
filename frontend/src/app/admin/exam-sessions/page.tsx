import type { Metadata } from "next";
import { SessionsManagement } from "@/features/exam-sessions/sessions-management";

export const metadata: Metadata = { title: "Exam sessions" };

export default function ExamSessionsPage() {
  return <SessionsManagement />;
}
