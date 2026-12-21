import type { MonitoringEvent, SupervisorReview } from "@/types";

function escapeCsvCell(value: unknown): string {
  const str = value === null || value === undefined ? "" : String(value);
  if (/[",\r\n]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

export function downloadEventsCsv(
  events: MonitoringEvent[],
  reviewsByEventId: Map<string, SupervisorReview[]>,
  monitoringSessionId: string
) {
  const headers = [
    "event_id",
    "occurred_at",
    "event_type",
    "description",
    "face_count",
    "confidence",
    "review_decision",
    "review_notes",
  ];
  const rows = events.map((event) => {
    const review = reviewsByEventId.get(event.id)?.[0];
    return [
      event.id,
      event.occurred_at,
      event.event_type,
      event.description,
      event.face_count ?? "",
      event.confidence ?? "",
      review?.decision ?? "not_reviewed",
      review?.notes ?? "",
    ]
      .map(escapeCsvCell)
      .join(",");
  });

  const csv = [headers.join(","), ...rows].join("\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `monitoring-events-${monitoringSessionId.slice(0, 8)}.csv`;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}
