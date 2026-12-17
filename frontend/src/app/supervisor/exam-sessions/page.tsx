import type { Metadata } from "next";
import { SupervisorSessions } from "@/features/exam-sessions/supervisor-sessions";

export const metadata: Metadata = { title: "Assigned exam sessions" };

export default function SupervisorExamSessionsPage() {
  return <SupervisorSessions />;
}