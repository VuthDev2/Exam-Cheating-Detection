import type {
  ExamSession,
  MonitoringSession,
  StudentExamSessionContext,
} from "@/types";

export function makeSession(
  overrides: Partial<ExamSession> = {}
): ExamSession {
  return {
    id: "session-1",
    exam_id: "exam-1",
    scheduled_start: "2026-12-20T09:00:00Z",
    scheduled_end: "2026-12-20T10:00:00Z",
    status: "running",
    started_at: "2026-12-20T09:00:00Z",
    ended_at: null,
    created_at: "2026-12-10T10:00:00Z",
    updated_at: "2026-12-10T10:00:00Z",
    ...overrides,
  };
}

interface ContextOptions {
  title?: string;
  instructions?: string | null;
  durationMinutes?: number;
  sessionStatus?: string;
  scheduledStart?: string;
  scheduledEnd?: string;
  startedAt?: string | null;
  endedAt?: string | null;
  joinStatus?: string;
  joinedAt?: string | null;
  submittedAt?: string | null;
  noticeAcknowledged?: boolean;
  monitoringId?: string | null;
  monitoringStatus?: string | null;
  calibrationStatus?: string | null;
  canAcknowledgeNotice?: boolean;
  canJoin?: boolean;
  canStartMonitoring?: boolean;
  canRestartMonitoring?: boolean;
  canSubmit?: boolean;
  canStartAttempt?: boolean;
  attempt?: StudentExamSessionContext["attempt"];
  readiness?: string;
  blockingReasons?: string[];
}

export function makeContext(
  sessionId: string,
  options: ContextOptions = {}
): StudentExamSessionContext {
  return {
    session: {
      id: sessionId,
      status: options.sessionStatus ?? "running",
      scheduled_start:
        options.scheduledStart ?? "2026-12-20T09:00:00Z",
      scheduled_end: options.scheduledEnd ?? "2026-12-20T10:00:00Z",
      started_at: options.startedAt ?? "2026-12-20T09:00:00Z",
      ended_at: options.endedAt ?? null,
    },
    exam: {
      title: options.title ?? "Data Structures Final",
      instructions: options.instructions ?? null,
      duration_minutes: options.durationMinutes ?? 60,
      external_exam_url: null,
    },
    participation: {
      join_status: options.joinStatus ?? "invited",
      joined_at: options.joinedAt ?? null,
      submitted_at: options.submittedAt ?? null,
    },
    monitoring_notice: {
      notice_version: "1",
      acknowledged: options.noticeAcknowledged ?? false,
      acknowledged_at: options.noticeAcknowledged
        ? "2026-12-20T08:55:00Z"
        : null,
    },
    monitoring: {
      id: options.monitoringId ?? null,
      status: options.monitoringStatus ?? null,
      calibration_status: options.calibrationStatus ?? null,
      started_at: null,
      ended_at: null,
      readiness: options.readiness ?? "not_started",
      blocking_reasons: options.blockingReasons ?? [],
    },
    attempt: options.attempt ?? null,
    actions: {
      can_acknowledge_notice: options.canAcknowledgeNotice ?? true,
      can_join: options.canJoin ?? true,
      can_start_monitoring: options.canStartMonitoring ?? false,
      can_restart_monitoring: options.canRestartMonitoring ?? false,
      can_submit: options.canSubmit ?? false,
      can_start_attempt: options.canStartAttempt ?? false,
    },
  };
}

export function makeMonitoringSession(
  overrides: Partial<MonitoringSession> = {}
): MonitoringSession {
  return {
    id: "monitoring-1",
    participant_id: "participant-1",
    status: "ended",
    calibration_status: "calibrated",
    started_at: "2026-12-20T09:00:00Z",
    ended_at: "2026-12-20T10:00:00Z",
    created_at: "2026-12-20T08:59:00Z",
    updated_at: "2026-12-20T10:00:00Z",
    ...overrides,
  };
}
