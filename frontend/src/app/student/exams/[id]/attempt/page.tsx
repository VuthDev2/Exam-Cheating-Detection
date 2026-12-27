import { StudentExamAttempt } from "@/features/exam-sessions/student-attempt";

export default async function StudentExamAttemptPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <StudentExamAttempt sessionId={id} />;
}