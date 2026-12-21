"use client";

import { ExamSessionDetail } from "@/features/exam-sessions/exam-session-detail";

export function SupervisorExamSessionDetail({
  sessionId,
}: {
  sessionId: string;
}) {
  return <ExamSessionDetail sessionId={sessionId} context="supervisor" />;
}

export { SupervisorExamSessionDetail as ExamSessionDetail };
export { SupervisorExamSessionDetail as SupervisorExamSession };
