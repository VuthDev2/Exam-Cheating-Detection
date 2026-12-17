import type { Metadata } from "next";
import { StudentSessions } from "@/features/exam-sessions/student-sessions";

export const metadata: Metadata = { title: "My exams" };

export default function StudentExamsPage() {
  return <StudentSessions />;
}