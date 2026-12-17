import { StudentSessionDetail } from "@/features/exam-sessions/student-session-detail";

export default async function StudentExamDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <StudentSessionDetail sessionId={id} />;
}