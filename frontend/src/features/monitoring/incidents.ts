import type { MonitoringEvent } from "@/types";

export interface GroupedIncident {
  id: string;
  event_type: MonitoringEvent["event_type"];
  count: number;
  start_at: string;
  end_at: string;
  duration_seconds: number;
  max_confidence: number | null;
  sample_event: MonitoringEvent;
}

export interface RiskSummary {
  score: number;
  level: "low" | "moderate" | "high";
  label: string;
  tone: "success" | "warning" | "danger";
  incidentCount: number;
}

const EVENT_WEIGHTS: Record<string, number> = {
  MULTIPLE_FACES: 25,
  PROHIBITED_OBJECT: 25,
  TAB_SWITCH: 15,
  NO_FACE_DETECTED: 12,
  VOICE_DETECTED: 10,
  HEAD_ORIENTATION_CHANGE: 6,
  EYE_MOVEMENT: 5,
  MOUTH_MOVEMENT: 4,
};

const GROUP_GAP_MS = 60_000;

/**
 * Group consecutive monitoring events of the same type occurring within 60s
 * into single timed incident spans so proctors are not flooded by frame-level duplicates.
 */
export function groupMonitoringIncidents(
  events: MonitoringEvent[]
): GroupedIncident[] {
  if (events.length === 0) return [];
  const sorted = [...events].sort(
    (a, b) =>
      new Date(a.occurred_at).getTime() - new Date(b.occurred_at).getTime()
  );

  const groups: GroupedIncident[] = [];
  for (const event of sorted) {
    const ts = new Date(event.occurred_at).getTime();
    const prev = groups[groups.length - 1];
    if (
      prev &&
      prev.event_type === event.event_type &&
      ts - new Date(prev.end_at).getTime() <= GROUP_GAP_MS
    ) {
      prev.count += 1;
      prev.end_at = event.occurred_at;
      prev.duration_seconds = Math.max(
        0,
        Math.round(
          (new Date(prev.end_at).getTime() -
            new Date(prev.start_at).getTime()) /
            1000
        )
      );
      if (
        event.confidence !== null &&
        (prev.max_confidence === null || event.confidence > prev.max_confidence)
      ) {
        prev.max_confidence = event.confidence;
      }
    } else {
      groups.push({
        id: event.id,
        event_type: event.event_type,
        count: 1,
        start_at: event.occurred_at,
        end_at: event.occurred_at,
        duration_seconds: 0,
        max_confidence: event.confidence,
        sample_event: event,
      });
    }
  }

  return groups.reverse();
}

/**
 * Compute an indicative 0-100 session risk score from grouped incidents.
 * Automated scores are advisory only; human review remains authoritative.
 */
export function computeSessionRisk(events: MonitoringEvent[]): RiskSummary {
  const incidents = groupMonitoringIncidents(events);
  let rawScore = 0;
  for (const incident of incidents) {
    const base = EVENT_WEIGHTS[incident.event_type] ?? 5;
    const durationBonus = Math.min(10, Math.floor(incident.duration_seconds / 15) * 2);
    rawScore += base + durationBonus;
  }
  const score = Math.min(100, rawScore);
  if (score >= 60) {
    return {
      score,
      level: "high",
      label: "High risk",
      tone: "danger",
      incidentCount: incidents.length,
    };
  }
  if (score >= 25) {
    return {
      score,
      level: "moderate",
      label: "Moderate risk",
      tone: "warning",
      incidentCount: incidents.length,
    };
  }
  return {
    score,
    level: "low",
    label: "Low risk",
    tone: "success",
    incidentCount: incidents.length,
  };
}
