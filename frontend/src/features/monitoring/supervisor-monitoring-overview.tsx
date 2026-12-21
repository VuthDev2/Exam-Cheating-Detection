"use client";

import { MonitoringOverview } from "@/features/monitoring/monitoring-overview";

export function SupervisorMonitoringOverview({
  initialExamSessionId,
}: {
  initialExamSessionId?: string;
}) {
  return (
    <MonitoringOverview
      initialExamSessionId={initialExamSessionId}
      basePath="/supervisor"
    />
  );
}

export { SupervisorMonitoringOverview as SupervisorMonitoring };
export { SupervisorMonitoringOverview as MonitoringOverview };
