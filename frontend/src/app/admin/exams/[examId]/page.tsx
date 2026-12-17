import type { Metadata } from "next";
import { ExamDetail } from "@/features/exams/exam-detail";

export const metadata: Metadata = { title: "Exam details" };

export default async function ExamDetailPage({
  params,
}: {
  params: Promise<{ examId: string }>;
}) {
  const { examId } = await params;
  return <ExamDetail examId={examId} />;
}
