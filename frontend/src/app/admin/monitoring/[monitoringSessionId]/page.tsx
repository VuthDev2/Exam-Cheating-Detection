import type { Metadata } from "next";
import { MonitoringDetail } from "@/features/monitoring/monitoring-detail";

export const metadata: Metadata = { title: "Monitoring session" };

export default async function MonitoringSessionDetailPage({
  params,
  searchParams,
}: {
  params: Promise<{ monitoringSessionId: string }>;
  searchParams: Promise<{ exam_session_id?: string | string[] }>;
}) {
  const { monitoringSessionId } = await params;
  const query = await searchParams;
  const examSessionId =
    typeof query.exam_session_id === "string"
      ? query.exam_session_id
      : undefined;
  return (
    <MonitoringDetail
      monitoringSessionId={monitoringSessionId}
      examSessionId={examSessionId}
    />
  );
}
