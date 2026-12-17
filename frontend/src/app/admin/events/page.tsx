import type { Metadata } from "next";
import { EventReview } from "@/features/monitoring/event-review";

export const metadata: Metadata = { title: "Event review" };

export default async function EventsPage({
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
    <EventReview
      initialExamSessionId={examSessionId}
      initialMonitoringSessionId={monitoringSessionId}
    />
  );
}
