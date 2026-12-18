import type {
  Exam,
  ExamSession,
  MonitoringEvent,
  MonitoringSession,
  Participant,
  SupervisorReview,
  User,
} from "@/types";

export const EXAM_ID = "exam-1";
export const EXAM_SESSION_ID = "exam-session-1";
export const PARTICIPANT_ID = "participant-1";
export const STUDENT_ID = "student-1";
export const MONITORING_SESSION_ID = "mon00001-aaaa";

export function page<T>(items: T[], total: number, limit = 10, offset = 0) {
  return { items, total, limit, offset };
}

export function makeExam(): Exam {
  return {
    id: EXAM_ID,
    title: "Algebra Midterm",
    description: null,
    scheduled_start: null,
    scheduled_end: null,
    duration_minutes: 60,
    status: "published",
    created_by: "admin-1",
    created_at: "2026-12-10T10:00:00Z",
    updated_at: "2026-12-10T10:00:00Z",
  };
}

export function makeExamSession(): ExamSession {
  return {
    id: EXAM_SESSION_ID,
    exam_id: EXAM_ID,
    scheduled_start: "2026-12-20T09:00:00Z",
    scheduled_end: "2026-12-20T10:00:00Z",
    status: "running",
    started_at: "2026-12-20T09:00:00Z",
    ended_at: null,
    created_at: "2026-12-10T10:00:00Z",
    updated_at: "2026-12-10T10:00:00Z",
  };
}

export function makeStudent(index = 1): User {
  return {
    id: index === 1 ? STUDENT_ID : `student-${index}`,
    email: `student${index}@example.com`,
    full_name: index === 1 ? "Student One" : `Student ${index}`,
    role: "student",
    status: "active",
  };
}

export function makeParticipant(): Participant {
  return {
    id: PARTICIPANT_ID,
    exam_session_id: EXAM_SESSION_ID,
    student_id: STUDENT_ID,
    student_name: "Student One",
    join_status: "joined",
    joined_at: "2026-12-20T09:05:00Z",
    submitted_at: null,
    created_at: "2026-12-10T10:00:00Z",
    updated_at: "2026-12-20T09:05:00Z",
  };
}

export function makeMonitoringSession(
  overrides: Partial<MonitoringSession> = {}
): MonitoringSession {
  return {
    id: MONITORING_SESSION_ID,
    participant_id: PARTICIPANT_ID,
    status: "monitoring",
    calibration_status: "calibrated",
    started_at: "2026-12-20T09:06:00Z",
    ended_at: null,
    created_at: "2026-12-20T09:05:00Z",
    updated_at: "2026-12-20T09:06:00Z",
    worker_available: true,
    worker_state: "running",
    ...overrides,
  };
}

export function makeEvent(
  index: number,
  overrides: Partial<MonitoringEvent> = {}
): MonitoringEvent {
  const types = [
    "NO_FACE_DETECTED",
    "MULTIPLE_FACES",
    "HEAD_ORIENTATION_CHANGE",
    "EYE_MOVEMENT",
    "MOUTH_MOVEMENT",
  ] as const;
  return {
    id: `event-${index}`,
    event_type: types[(index - 1) % types.length],
    description: `Observation ${index}`,
    confidence: null,
    face_count: index === 1 ? 0 : null,
    occurred_at: `2026-12-20T09:${String(10 + index).padStart(2, "0")}:00Z`,
    ...overrides,
  };
}

export function makeReview(
  overrides: Partial<SupervisorReview> = {}
): SupervisorReview {
  return {
    id: "review-1",
    monitoring_session_id: MONITORING_SESSION_ID,
    monitoring_event_id: "event-1",
    reviewer_id: "supervisor-1",
    decision: "needs_attention",
    notes: "Follow up with the student.",
    created_at: "2026-12-20T09:30:00Z",
    ...overrides,
  };
}
