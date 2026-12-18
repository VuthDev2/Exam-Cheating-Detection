import type { Metadata } from "next";
import { SupervisorStudentDetail } from "@/features/participants/supervisor-student-detail";

export const metadata: Metadata = { title: "Student details" };

export default async function SupervisorStudentPage({
  params,
  searchParams,
}: {
  params: Promise<{ userId: string }>;
  searchParams: Promise<{ exam_session_id?: string | string[] }>;
}) {
  const { userId } = await params;
  const query = await searchParams;
  const examSessionId =
    typeof query.exam_session_id === "string"
      ? query.exam_session_id
      : undefined;

  return (
    <SupervisorStudentDetail
      studentId={userId}
      examSessionId={examSessionId}
    />
  );
}
