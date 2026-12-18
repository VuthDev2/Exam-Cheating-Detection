export type Role = "administrator" | "supervisor" | "student";

export type UserStatus = "active" | "disabled";

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  status: UserStatus;
  created_at?: string;
  updated_at?: string;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

export type AuthStatus =
  | "unauthenticated"
  | "authenticating"
  | "authenticated"
  | "expired";

export interface ApiErrorBody {
  error?: {
    code?: string;
    message?: string;
  };
  detail?: string;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export type ExamStatus = "draft" | "published" | "archived";
export type ExamSessionStatus = "scheduled" | "running" | "finished" | "cancelled";

export interface Exam {
  id: string;
  title: string;
  description: string | null;
  scheduled_start: string | null;
  scheduled_end: string | null;
  duration_minutes: number;
  status: ExamStatus;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface ExamSession {
  id: string;
  exam_id: string;
  scheduled_start: string;
  scheduled_end: string;
  status: ExamSessionStatus;
  started_at: string | null;
  ended_at: string | null;
  created_at: string;
  updated_at: string;
}

export type ParticipantJoinStatus =
  | "invited"
  | "joined"
  | "submitted"
  | "absent";

export interface Participant {
  id: string;
  exam_session_id: string;
  student_id: string;
  student_name?: string | null;
  join_status: ParticipantJoinStatus;
  joined_at: string | null;
  submitted_at: string | null;
  created_at: string;
  updated_at: string;
}

export type MonitoringSessionStatus =
  | "pending"
  | "connecting"
  | "calibrating"
  | "monitoring"
  | "disconnected"
  | "failed"
  | "ended";

export type MonitoringCalibrationStatus =
  | "not_started"
  | "collecting"
  | "calibrated"
  | "failed";

export type MonitoringWorkerState = "running" | "unavailable" | string;

export interface MonitoringSession {
  id: string;
  participant_id: string;
  status: MonitoringSessionStatus;
  calibration_status: MonitoringCalibrationStatus;
  started_at: string | null;
  ended_at: string | null;
  created_at: string;
  updated_at: string;
  worker_available: boolean;
  worker_state: MonitoringWorkerState;
}

export type MonitoringEventType =
  | "NO_FACE_DETECTED"
  | "MULTIPLE_FACES"
  | "HEAD_ORIENTATION_CHANGE"
  | "EYE_MOVEMENT"
  | "MOUTH_MOVEMENT";

export interface MonitoringEvent {
  id: string;
  event_type: MonitoringEventType | string;
  description: string;
  confidence: number | null;
  face_count: number | null;
  occurred_at: string;
}

export type ReviewDecision =
  | "no_issue"
  | "needs_attention"
  | "inconclusive";

export interface SupervisorReview {
  id: string;
  monitoring_session_id: string;
  monitoring_event_id: string | null;
  reviewer_id: string;
  decision: ReviewDecision | string;
  notes: string | null;
  created_at: string;
}
