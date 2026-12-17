import type { Metadata } from "next";
import { ExamSessionDetail } from "@/features/exam-sessions/exam-session-detail";

export const metadata: Metadata = { title: "Exam session details" };

export default async function ExamSessionDetailPage({
  params,
}: {
  params: Promise<{ sessionId: string }>;
}) {
  const { sessionId } = await params;
  return <ExamSessionDetail sessionId={sessionId} />;
}
