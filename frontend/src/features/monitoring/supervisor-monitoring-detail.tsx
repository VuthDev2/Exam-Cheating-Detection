"use client";

import { MonitoringDetail } from "@/features/monitoring/monitoring-detail";

export function SupervisorMonitoringDetail({
  monitoringSessionId,
  examSessionId,
}: {
  monitoringSessionId: string;
  examSessionId?: string;
}) {
  return (
    <MonitoringDetail
      monitoringSessionId={monitoringSessionId}
      examSessionId={examSessionId}
      context="supervisor"
    />
  );
}

export { SupervisorMonitoringDetail as SupervisorMonitoring };
export { SupervisorMonitoringDetail as MonitoringDetail };
