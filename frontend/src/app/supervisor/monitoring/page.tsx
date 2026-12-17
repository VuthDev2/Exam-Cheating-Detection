import type { Metadata } from "next";
import { SupervisorMonitoringOverview } from "@/features/monitoring/supervisor-monitoring-overview";

export const metadata: Metadata = { title: "Monitoring" };

export default async function SupervisorMonitoringPage({
  searchParams,
}: {
  searchParams: Promise<{ exam_session_id?: string | string[] }>;
}) {
  const params = await searchParams;
  const examSessionId =
    typeof params.exam_session_id === "string"
      ? params.exam_session_id
      : undefined;
  return <SupervisorMonitoringOverview initialExamSessionId={examSessionId} />;
}