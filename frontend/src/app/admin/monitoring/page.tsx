import type { Metadata } from "next";
import { MonitoringOverview } from "@/features/monitoring/monitoring-overview";

export const metadata: Metadata = { title: "Monitoring" };

export default async function MonitoringPage({
  searchParams,
}: {
  searchParams: Promise<{ exam_session_id?: string | string[] }>;
}) {
  const params = await searchParams;
  const examSessionId =
    typeof params.exam_session_id === "string"
      ? params.exam_session_id
      : undefined;
  return <MonitoringOverview initialExamSessionId={examSessionId} />;
}
