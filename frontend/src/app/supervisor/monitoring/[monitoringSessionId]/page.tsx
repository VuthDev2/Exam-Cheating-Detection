import { SupervisorMonitoringDetail } from "@/features/monitoring/supervisor-monitoring-detail";

export default async function SupervisorMonitoringDetailPage({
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
    <SupervisorMonitoringDetail
      monitoringSessionId={monitoringSessionId}
      examSessionId={examSessionId}
    />
  );
}