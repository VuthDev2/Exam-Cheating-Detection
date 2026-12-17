import type { Metadata } from "next";
import { SupervisorEventReview } from "@/features/monitoring/supervisor-event-review";

export const metadata: Metadata = { title: "Event review" };

export default async function SupervisorReviewsPage({
  searchParams,
}: {
  searchParams: Promise<{
    exam_session_id?: string | string[];
    monitoring_session_id?: string | string[];
  }>;
}) {
  const query = await searchParams;
  const examSessionId =
    typeof query.exam_session_id === "string"
      ? query.exam_session_id
      : undefined;
  const monitoringSessionId =
    typeof query.monitoring_session_id === "string"
      ? query.monitoring_session_id
      : undefined;
  return (
    <SupervisorEventReview
      initialExamSessionId={examSessionId}
      initialMonitoringSessionId={monitoringSessionId}
    />
  );
}