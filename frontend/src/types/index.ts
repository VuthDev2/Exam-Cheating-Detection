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
    details?: unknown;
  };
  detail?: string;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export type QuestionType =
  | "multiple_choice"
  | "multiple_select"
  | "true_false"
  | "short_answer"
  | "long_answer";

export interface ExamQuestionOption {
  id: string;
  question_id: string;
  option_text: string;
  position: number;
  created_at: string;
  updated_at: string;
}

export interface SubmissionReceipt {
  exam_title: string;
  status: string;
  submitted_at: string | null;
  answered_count: number;
  unanswered_count: number;
  total_questions: number;
}

export interface ExamAnswer {
  id: string;
  attempt_id: string;
  question_id: string;
  selected_option_ids: string[] | null;
  text_answer: string | null;
  saved_at: string;
  created_at: string;
  updated_at: string;
}

export interface ManualGradingQuestion {
  question_id: string;
  prompt: string;
  question_type: string;
  max_marks: number;
  student_answer_text: string | null;
  selected_option_ids: string[];
  awarded_marks: number | null;
  feedback: string | null;
  grading_status: string;
  grading_method: string | null;
  grader_id: string | null;
  graded_at: string | null;
}

export interface ManualGradingSummary {
  attempt_id: string;
  status: string;
  total_awarded_marks: number;
  total_max_marks: number;
  graded_at: string | null;
  questions: ManualGradingQuestion[];
}

export interface ResultRead {
  attempt_id: string;
  status: string;
  awarded_marks: number;
  max_marks: number;
  percentage: number;
  needs_review: boolean;
  finalized_at: string;
  finalized_by: string | null;
  published_at: string | null;
  published_by: string | null;
  snapshot: { question_id: string; awarded_marks: number; max_marks: number; status: string }[] | null;
}

export interface StudentResultRead {
  attempt_id: string;
  exam_title: string;
  awarded_marks: number;
  max_marks: number;
  percentage: number;
  published_at: string | null;
}

export interface AttemptGradingSummary {
  attempt_id: string;
  status: string;
  total_awarded_marks: number;
  total_max_marks: number;
  graded_at: string | null;
}

export interface ExamScoreSummaryRead {
  exam_id: string;
  exam_title: string;
  published_count: number;
  average_percentage: number;
  highest_percentage: number;
  lowest_percentage: number;
}

export interface StudentAnswerReviewItem {
  question_id: string;
  prompt: string;
  question_type: string;
  max_marks: number;
  awarded_marks: number | null;
  feedback: string | null;
  answer_text: string | null;
  selected_option_texts: string[];
}

export interface StudentResultReviewRead {
  attempt_id: string;
  exam_title: string;
  awarded_marks: number;
  max_marks: number;
  percentage: number;
  published_at: string | null;
  questions: StudentAnswerReviewItem[];
}

export interface QuestionBankOption {
  text: string;
  is_correct: boolean;
}

export interface QuestionBankItem {
  id: string;
  question_type: string;
  prompt: string;
  marks: number;
  options: QuestionBankOption[];
  accepted_text_answers: string[];
  requires_manual_grading: boolean;
  created_at: string;
  updated_at: string;
}

export interface QuestionBankItemCreateInput {
  question_type: QuestionType;
  prompt: string;
  marks: number;
  options: QuestionBankOption[];
  accepted_text_answers: string[];
  requires_manual_grading: boolean;
}

export interface PendingFinalizationRead {
  attempt_id: string;
  exam_title: string;
  grading_status: string;
  needs_review: boolean;
}

export interface PublicationRead {
  id: string;
  result_id: string;
  published_by: string | null;
  published_at: string;
}

export interface ExamAttempt {
  id: string;
  exam_session_id: string;
  participant_id: string;
  status: "in_progress" | "submitted" | "expired";
  started_at: string;
  deadline: string;
  submitted_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface StudentExamQuestionOption {
  id: string;
  option_text: string;
  position: number;
}

export interface StudentExamQuestion {
  id: string;
  question_type: QuestionType;
  prompt: string;
  marks: number;
  position: number;
  is_required: boolean;
  options: StudentExamQuestionOption[];
}

export interface ExamQuestionCorrectAnswer {
  question_id: string;
  correct_option_ids: string[] | null;
  accepted_text_answers: string[] | null;
  requires_manual_grading: boolean;
}

export interface ExamQuestion {
  id: string;
  exam_id: string;
  question_type: QuestionType;
  prompt: string;
  marks: number;
  position: number;
  is_required: boolean;
  created_at: string;
  updated_at: string;
  options: ExamQuestionOption[];
}

export interface ExamQuestionImportError {
  row: number;
  message: string;
}

export interface ExamQuestionImportResult {
  imported: number;
  questions: ExamQuestion[];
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
  allow_link_join?: boolean;
  join_code?: string | null;
  created_at: string;
  updated_at: string;
}

export interface SupervisorAssignment {
  id: string;
  exam_session_id: string;
  supervisor_id: string;
  supervisor_name: string;
  supervisor_email: string;
  supervisor_status: UserStatus;
  assigned_by: string | null;
  assigned_at: string;
  unassigned_by: string | null;
  unassigned_at: string | null;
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
  worker_available?: boolean;
  worker_state?: MonitoringWorkerState;
}

/** Student-safe monitoring projection returned by `/me/monitoring-sessions`.
 * It intentionally has no participant or worker fields. */
export interface StudentMonitoringSession {
  id: string;
  status: MonitoringSessionStatus;
  calibration_status: MonitoringCalibrationStatus;
  started_at: string | null;
  ended_at: string | null;
}

export interface StudentExamSessionContext {
  session: {
    id: string;
    status: string;
    scheduled_start: string;
    scheduled_end: string;
    started_at: string | null;
    ended_at: string | null;
    allow_link_join?: boolean;
    requires_join_code?: boolean;
  };
  exam: {
    title: string;
    instructions: string | null;
    duration_minutes: number;
    external_exam_url: string | null;
  };
  participation: {
    join_status: string;
    joined_at: string | null;
    submitted_at: string | null;
  };
  monitoring_notice: {
    notice_version: string;
    acknowledged: boolean;
    acknowledged_at: string | null;
  };
  monitoring: {
    id: string | null;
    status: string | null;
    calibration_status: string | null;
    started_at: string | null;
    ended_at: string | null;
    readiness: string;
    blocking_reasons: string[];
  };
  attempt?: {
    id: string;
    status: "in_progress" | "submitted" | "expired";
    started_at: string;
    deadline: string;
    submitted_at: string | null;
  } | null;
  actions: {
    can_acknowledge_notice: boolean;
    can_join: boolean;
    can_start_monitoring: boolean;
    can_restart_monitoring: boolean;
    can_submit: boolean;
    can_start_attempt: boolean;
  };
}

export type MonitoringEventType =
  | "NO_FACE_DETECTED"
  | "MULTIPLE_FACES"
  | "HEAD_ORIENTATION_CHANGE"
  | "EYE_MOVEMENT"
  | "MOUTH_MOVEMENT"
  | "PROHIBITED_OBJECT"
  | "VOICE_DETECTED"
  | "TAB_SWITCH"
  | "WINDOW_BLUR"
  | "FOCUS_LOSS";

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

export type RetentionApprovalStatus = "draft" | "approved" | "revoked";

export interface RetentionPolicy {
  id: string;
  record_category: string;
  retention_duration_days: number | null;
  policy_version: string;
  approval_status: RetentionApprovalStatus;
  effective_date: string | null;
  approving_authority: string | null;
  legal_hold_supported: boolean;
  active: boolean;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface RetentionDryRunReport {
  evaluation_id: string;
  evaluated_at: string;
  policy_id: string;
  policy_version: string;
  record_category: string;
  retention_duration_days: number | null;
  effective_date: string | null;
  candidate_count: number;
  excluded_count: number;
  blocked_count: number;
  unsupported: boolean;
  legal_hold_status: string;
  eligibility_rules: string;
  candidate_ids: string[];
  dependent_counts: Record<string, number>;
}
