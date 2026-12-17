import { SupervisorExamSessionDetail } from "@/features/exam-sessions/supervisor-exam-session-detail";

export default async function SupervisorExamSessionDetailAliasPage({
  params,
}: {
  params: Promise<{ sessionId: string }>;
}) {
  const { sessionId } = await params;
  return <SupervisorExamSessionDetail sessionId={sessionId} />;
}