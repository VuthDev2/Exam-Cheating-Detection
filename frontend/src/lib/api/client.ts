import type {
  ApiErrorBody,
  AttemptGradingSummary,
  Exam,
  ExamScoreSummaryRead,
  QuestionBankItem,
  QuestionBankItemCreateInput,
  StudentResultReviewRead,
  ExamAnswer,
  ExamAttempt,
  ExamQuestion,
  ExamQuestionCorrectAnswer,
  ExamQuestionImportResult,
  ExamQuestionOption,
  ExamSession,
  ExamStatus,
  LoginRequest,
  ManualGradingQuestion,
  ManualGradingSummary,
  LoginResponse,
  MonitoringEvent,
  MonitoringEventType,
  MonitoringSession,
  PaginatedResponse,
  Participant,
  PendingFinalizationRead,
  PublicationRead,
  ResultRead,
  RetentionDryRunReport,
  RetentionPolicy,
  StudentResultRead,
  QuestionType,
  ParticipantJoinStatus,
  Role,
  StudentExamQuestion,
  StudentExamSessionContext,
  SubmissionReceipt,
  StudentMonitoringSession,
  SupervisorAssignment,
  SupervisorReview,
  User,
  UserStatus,
} from "@/types";

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, "") || "/api/v1";

let accessToken: string | null = null;
let onUnauthorized: (() => void) | null = null;

export function setAccessToken(token: string | null) {
  accessToken = token;
}

export function getAccessToken() {
  return accessToken;
}

export function setUnauthorizedHandler(handler: (() => void) | null) {
  onUnauthorized = handler;
}

function notifyUnauthorized() {
  if (onUnauthorized) onUnauthorized();
}

export class ApiError extends Error {
  status: number;
  code?: string;
  retryAfter?: string | null;
  details?: unknown;

  constructor(
    message: string,
    status: number,
    code?: string,
    details?: unknown
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

interface RequestOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  auth?: boolean;
}

export async function apiRequest<T>(
  path: string,
  options: RequestOptions = {}
): Promise<T> {
  const { body, auth = true, headers: givenHeaders, ...rest } = options;
  const headers = new Headers(givenHeaders);

  if (body !== undefined) {
    headers.set("Content-Type", "application/json");
  }
  if (auth && accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...rest,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(
      "Cannot reach the API server. Check that the backend is running.",
      0,
      "network_error"
    );
  }

  if (!response.ok) {
    let message = response.statusText || "Request failed";
    let code: string | undefined;
    let details: unknown;
    try {
      const data = (await response.json()) as ApiErrorBody;
      message = data.error?.message || data.detail || message;
      code = data.error?.code;
      details = data.error?.details;
    } catch {
      // Response had no JSON body.
    }
    if (response.status === 401 && auth) {
      notifyUnauthorized();
    }
    throw new ApiError(message, response.status, code, details);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

async function apiBlobRequest(path: string): Promise<Blob> {
  const headers = new Headers();
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { headers });
  } catch {
    throw new ApiError(
      "Cannot reach the API server. Check that the backend is running.",
      0,
      "network_error"
    );
  }
  if (!response.ok) {
    let message = response.statusText || "Request failed";
    let code: string | undefined;
    try {
      const data = (await response.json()) as ApiErrorBody;
      message = data.error?.message || data.detail || message;
      code = data.error?.code;
    } catch {
      // Response had no JSON body.
    }
    if (response.status === 401) notifyUnauthorized();
    throw new ApiError(message, response.status, code);
  }
  return await response.blob();
}

export function saveDownloadedBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const authApi = {
  login: (payload: LoginRequest) =>
    apiRequest<LoginResponse>("/auth/login", {
      method: "POST",
      body: payload,
      auth: false,
    }),
  me: () => apiRequest<User>("/auth/me"),
  logout: () =>
    apiRequest<void>("/auth/logout", {
      method: "POST",
    }),
};

export const healthApi = {
  check: () =>
    apiRequest<{ status: string; application: string }>("/health", {
      auth: false,
    }),
};

function withQuery(path: string, params: Record<string, string | number | undefined>) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") {
      search.set(key, String(value));
    }
  }
  const query = search.toString();
  return query ? `${path}?${query}` : path;
}

export interface ListUsersParams {
  limit?: number;
  offset?: number;
  role?: Role;
  status?: UserStatus;
}

export interface UserCreateInput {
  email: string;
  full_name: string;
  password: string;
  role: Role;
}

export interface UserUpdateInput {
  full_name?: string;
  role?: Role;
  status?: UserStatus;
}

export interface UserPasswordResetInput {
  password: string;
}

export const usersApi = {
  list: (params: ListUsersParams = {}) =>
    apiRequest<User[]>(
      withQuery("/users", {
        limit: params.limit,
        offset: params.offset,
        role: params.role,
        status: params.status,
      })
    ),
  get: (id: string) => apiRequest<User>(`/users/${id}`),
  create: (payload: UserCreateInput) =>
    apiRequest<User>("/users", { method: "POST", body: payload }),
  update: (id: string, payload: UserUpdateInput) =>
    apiRequest<User>(`/users/${id}`, { method: "PATCH", body: payload }),
  resetPassword: (id: string, payload: UserPasswordResetInput) =>
    apiRequest<void>(`/users/${id}/password-reset`, {
      method: "POST",
      body: payload,
    }),
  remove: (id: string) =>
    apiRequest<void>(`/users/${id}`, { method: "DELETE" }),
};

export interface ListExamsParams {
  limit?: number;
  offset?: number;
  status?: ExamStatus;
}

export interface ExamCreateInput {
  title: string;
  description: string | null;
  scheduled_start: string | null;
  scheduled_end: string | null;
  duration_minutes: number;
  status: ExamStatus;
}

export interface ExamUpdateInput {
  title?: string;
  description?: string | null;
  scheduled_start?: string | null;
  scheduled_end?: string | null;
  duration_minutes?: number;
  status?: ExamStatus;
}

export const examsApi = {
  list: (params: ListExamsParams = {}) =>
    apiRequest<PaginatedResponse<Exam>>(
      withQuery("/exams", {
        limit: params.limit,
        offset: params.offset,
        status: params.status,
      })
    ),
  get: (id: string) => apiRequest<Exam>(`/exams/${id}`),
  create: (payload: ExamCreateInput) =>
    apiRequest<Exam>("/exams", { method: "POST", body: payload }),
  update: (id: string, payload: ExamUpdateInput) =>
    apiRequest<Exam>(`/exams/${id}`, { method: "PATCH", body: payload }),
  remove: (id: string) =>
    apiRequest<void>(`/exams/${id}`, { method: "DELETE" }),
};

export const examQuestionsApi = {
  list: (examId: string) =>
    apiRequest<ExamQuestion[]>(
      `/exams/${examId}/questions`
    ),
  get: (examId: string, questionId: string) =>
    apiRequest<ExamQuestion>(
      `/exams/${examId}/questions/${questionId}`
    ),
  create: (
    examId: string,
    payload: {
      question_type: QuestionType;
      prompt: string;
      marks: number;
      position: number;
      is_required: boolean;
    }
  ) =>
    apiRequest<ExamQuestion>(
      `/exams/${examId}/questions`,
      { method: "POST", body: payload }
    ),
  update: (
    examId: string,
    questionId: string,
    payload: Partial<{
      question_type: QuestionType;
      prompt: string;
      marks: number;
      position: number;
      is_required: boolean;
    }>
  ) =>
    apiRequest<ExamQuestion>(
      `/exams/${examId}/questions/${questionId}`,
      { method: "PATCH", body: payload }
    ),
  remove: (examId: string, questionId: string) =>
    apiRequest<void>(
      `/exams/${examId}/questions/${questionId}`,
      { method: "DELETE" }
    ),
  reorder: (examId: string, questionIds: string[]) =>
    apiRequest<ExamQuestion[]>(
      `/exams/${examId}/questions/reorder`,
      { method: "POST", body: { question_ids: questionIds } }
    ),
  importQuestions: (examId: string, content: string) =>
    apiRequest<ExamQuestionImportResult>(
      `/exams/${examId}/questions/import`,
      { method: "POST", body: { content } }
    ),
  listOptions: (examId: string, questionId: string) =>
    apiRequest<ExamQuestionOption[]>(
      `/exams/${examId}/questions/${questionId}/options`
    ),
  createOption: (
    examId: string,
    questionId: string,
    payload: { option_text: string; position: number }
  ) =>
    apiRequest<ExamQuestionOption>(
      `/exams/${examId}/questions/${questionId}/options`,
      { method: "POST", body: payload }
    ),
  updateOption: (
    examId: string,
    questionId: string,
    optionId: string,
    payload: Partial<{ option_text: string; position: number }>
  ) =>
    apiRequest<ExamQuestionOption>(
      `/exams/${examId}/questions/${questionId}/options/${optionId}`,
      { method: "PATCH", body: payload }
    ),
  removeOption: (
    examId: string,
    questionId: string,
    optionId: string
  ) =>
    apiRequest<void>(
      `/exams/${examId}/questions/${questionId}/options/${optionId}`,
      { method: "DELETE" }
    ),
  reorderOptions: (
    examId: string,
    questionId: string,
    optionIds: string[]
  ) =>
    apiRequest<ExamQuestionOption[]>(
      `/exams/${examId}/questions/${questionId}/options/reorder`,
      { method: "POST", body: { option_ids: optionIds } }
    ),
};

export const examQuestionCorrectAnswersApi = {
  get: (examId: string, questionId: string) =>
    apiRequest<ExamQuestionCorrectAnswer>(
      `/exams/${examId}/questions/${questionId}/correct-answer`
    ),
  create: (
    examId: string,
    questionId: string,
    payload: {
      correct_option_ids?: string[] | null;
      accepted_text_answers?: string[] | null;
      requires_manual_grading?: boolean;
    }
  ) =>
    apiRequest<ExamQuestionCorrectAnswer>(
      `/exams/${examId}/questions/${questionId}/correct-answer`,
      { method: "POST", body: payload }
    ),
  update: (
    examId: string,
    questionId: string,
    payload: {
      correct_option_ids?: string[] | null;
      accepted_text_answers?: string[] | null;
      requires_manual_grading?: boolean;
    }
  ) =>
    apiRequest<ExamQuestionCorrectAnswer>(
      `/exams/${examId}/questions/${questionId}/correct-answer`,
      { method: "PATCH", body: payload }
    ),
  remove: (examId: string, questionId: string) =>
    apiRequest<void>(
      `/exams/${examId}/questions/${questionId}/correct-answer`,
      { method: "DELETE" }
    ),
};

export const examAttemptsApi = {
  get: (sessionId: string) =>
    apiRequest<ExamAttempt>(`/exam-sessions/${sessionId}/attempt`),
  create: (sessionId: string) =>
    apiRequest<ExamAttempt>(`/exam-sessions/${sessionId}/attempt`, {
      method: "POST",
    }),
  questions: (sessionId: string) =>
    apiRequest<StudentExamQuestion[]>(
      `/exam-sessions/${sessionId}/attempt/questions`
    ),
  submit: (sessionId: string) =>
    apiRequest<ExamAttempt>(
      `/exam-sessions/${sessionId}/attempt/submit`,
      { method: "POST" }
    ),
  receipt: (sessionId: string) =>
    apiRequest<SubmissionReceipt>(
      `/exam-sessions/${sessionId}/attempt/receipt`
    ),
};

export const examAnswersApi = {
  list: (sessionId: string) =>
    apiRequest<ExamAnswer[]>(
      `/exam-sessions/${sessionId}/attempt/answers`
    ),
  save: (
    sessionId: string,
    questionId: string,
    payload: {
      selected_option_ids?: string[] | null;
      text_answer?: string | null;
    }
  ) =>
    apiRequest<ExamAnswer>(
      `/exam-sessions/${sessionId}/attempt/answers/${questionId}`,
      { method: "PUT", body: payload }
    ),
};

export interface ListExamSessionsParams {
  limit?: number;
  offset?: number;
  exam_id?: string;
  status?: "scheduled" | "running" | "finished" | "cancelled";
}

export interface ExamSessionCreateInput {
  exam_id: string;
  scheduled_start: string;
  scheduled_end: string;
  allow_link_join?: boolean;
  join_code?: string | null;
}

export interface ExamSessionUpdateInput {
  scheduled_start?: string;
  scheduled_end?: string;
  allow_link_join?: boolean;
  join_code?: string | null;
}

export interface ExamSessionLifecycleAction {
  start: (id: string) => Promise<ExamSession>;
  finish: (id: string) => Promise<ExamSession>;
  cancel: (id: string) => Promise<ExamSession>;
}

export const examSessionsApi = {
  list: (params: ListExamSessionsParams = {}) =>
    apiRequest<PaginatedResponse<ExamSession>>(
      withQuery("/exam-sessions", {
        limit: params.limit,
        offset: params.offset,
        exam_id: params.exam_id,
        status: params.status,
      })
    ),
  get: (id: string) => apiRequest<ExamSession>(`/exam-sessions/${id}`),
  create: (payload: ExamSessionCreateInput) =>
    apiRequest<ExamSession>("/exam-sessions", {
      method: "POST",
      body: payload,
    }),
  update: (id: string, payload: ExamSessionUpdateInput) =>
    apiRequest<ExamSession>(`/exam-sessions/${id}`, {
      method: "PATCH",
      body: payload,
    }),
  start: (id: string) =>
    apiRequest<ExamSession>(`/exam-sessions/${id}/start`, {
      method: "POST",
    }),
  finish: (id: string) =>
    apiRequest<ExamSession>(`/exam-sessions/${id}/finish`, {
      method: "POST",
    }),
  finishExpired: () =>
    apiRequest<{ finished: number; session_ids: string[] }>(
      "/exam-sessions/finish-expired",
      { method: "POST" }
    ),
  cancel: (id: string) =>
    apiRequest<ExamSession>(`/exam-sessions/${id}/cancel`, {
      method: "POST",
    }),
  remove: (id: string) =>
    apiRequest<void>(`/exam-sessions/${id}`, { method: "DELETE" }),
  mySessions: () => apiRequest<ExamSession[]>("/me/exam-sessions"),
  myParticipation: (sessionId: string) =>
    apiRequest<Participant>(`/exam-sessions/${sessionId}/participation`),
  getStudentContext: (sessionId: string) =>
    apiRequest<StudentExamSessionContext>(
      `/exam-sessions/${sessionId}/student-context`
    ),
  join: (sessionId: string, joinCode?: string) =>
    apiRequest<Participant>(`/exam-sessions/${sessionId}/join`, {
      method: "POST",
      ...(joinCode !== undefined && joinCode.trim()
        ? { body: { join_code: joinCode.trim() } }
        : {}),
    }),
  submit: (sessionId: string) =>
    apiRequest<Participant>(`/exam-sessions/${sessionId}/submit`, {
      method: "POST",
    }),
  listSupervisors: (sessionId: string, includeInactive = false) =>
    apiRequest<{ items: SupervisorAssignment[] }>(
      withQuery(`/exam-sessions/${sessionId}/supervisors`, {
        include_inactive: includeInactive ? "true" : undefined,
      })
    ),
  assignSupervisor: (sessionId: string, supervisorId: string) =>
    apiRequest<SupervisorAssignment>(
      `/exam-sessions/${sessionId}/supervisors`,
      { method: "POST", body: { supervisor_id: supervisorId } }
    ),
  unassignSupervisor: (sessionId: string, supervisorId: string) =>
    apiRequest<void>(
      `/exam-sessions/${sessionId}/supervisors/${supervisorId}`,
      { method: "DELETE" }
    ),
};

export const manualGradingApi = {
  get: (attemptId: string) =>
    apiRequest<ManualGradingSummary>(
      `/exam-attempts/${attemptId}/manual-grading`
    ),
  save: (
    attemptId: string,
    questionId: string,
    payload: { awarded_marks: number; feedback?: string | null }
  ) =>
    apiRequest<ManualGradingQuestion>(
      `/exam-attempts/${attemptId}/manual-grading/questions/${questionId}`,
      { method: "PUT", body: payload }
    ),
};

export const questionBankApi = {
  list: () => apiRequest<QuestionBankItem[]>("/question-bank"),
  create: (payload: QuestionBankItemCreateInput) =>
    apiRequest<QuestionBankItem>("/question-bank", {
      method: "POST",
      body: payload,
    }),
  remove: (itemId: string) =>
    apiRequest<void>(`/question-bank/${itemId}`, { method: "DELETE" }),
  addToExam: (examId: string, itemIds: string[]) =>
    apiRequest<{ imported: number }>(
      `/exams/${examId}/questions/from-bank`,
      { method: "POST", body: { item_ids: itemIds } }
    ),
};

export const resultsApi = {
  scoreSummary: () =>
    apiRequest<ExamScoreSummaryRead[]>("/results/summary"),
  pendingFinalization: () =>
    apiRequest<PendingFinalizationRead[]>("/results/pending-finalization"),
  get: (attemptId: string) =>
    apiRequest<ResultRead>(`/exam-attempts/${attemptId}/result`),
  gradeAttempt: (attemptId: string) =>
    apiRequest<AttemptGradingSummary>(
      `/exam-attempts/${attemptId}/grade`,
      { method: "POST" }
    ),
  finalize: (attemptId: string) =>
    apiRequest<ResultRead>(`/exam-attempts/${attemptId}/finalize`, {
      method: "POST",
    }),
  publish: (attemptId: string) =>
    apiRequest<ResultRead>(`/exam-attempts/${attemptId}/publish`, {
      method: "POST",
    }),
  publications: (attemptId: string) =>
    apiRequest<PublicationRead[]>(
      `/exam-attempts/${attemptId}/publications`
    ),
  myResults: () => apiRequest<StudentResultRead[]>("/me/results"),
  myResult: (attemptId: string) =>
    apiRequest<StudentResultRead>(`/me/results/${attemptId}`),
  myResultReview: (attemptId: string) =>
    apiRequest<StudentResultReviewRead>(`/me/results/${attemptId}/review`),
};

export const participantsApi = {
  list: (examSessionId: string) =>
    apiRequest<Participant[]>(`/exam-sessions/${examSessionId}/participants`),
  create: (examSessionId: string, studentId: string) =>
    apiRequest<Participant>(`/exam-sessions/${examSessionId}/participants`, {
      method: "POST",
      body: { student_id: studentId },
    }),
  update: (participantId: string, joinStatus: ParticipantJoinStatus) =>
    apiRequest<Participant>(`/participants/${participantId}`, {
      method: "PATCH",
      body: { join_status: joinStatus },
    }),
};

export type MonitoringEventReviewFilter =
  | "all"
  | "unreviewed"
  | "reviewed";

export interface ListMonitoringEventsParams {
  limit?: number;
  offset?: number;
  event_type?: MonitoringEventType;
  review_status?: MonitoringEventReviewFilter;
  prioritize_unreviewed?: boolean;
}

export interface MonitoringSessionStartResponse {
  monitoring_session: StudentMonitoringSession;
  worker_available?: boolean;
  worker_state?: string;
}

export interface MonitoringSessionStopResponse {
  monitoring_session: StudentMonitoringSession;
  worker_available?: boolean;
  worker_state?: string;
  result: string;
}

export const monitoringApi = {
  start: (examSessionId: string) =>
    apiRequest<MonitoringSessionStartResponse>(
      `/exam-sessions/${examSessionId}/monitoring-session`,
      { method: "POST" }
    ),
  getNoticeAcknowledgement: (examSessionId: string) =>
    apiRequest<{
      notice_version: string;
      acknowledged: boolean;
      acknowledged_at: string | null;
    }>(
      `/exam-sessions/${examSessionId}/monitoring-notice-acknowledgement`
    ),
  acknowledgeNotice: (
    examSessionId: string,
    noticeVersion: string
  ) =>
    apiRequest<{
      notice_version: string;
      acknowledged: boolean;
      acknowledged_at: string | null;
    }>(
      `/exam-sessions/${examSessionId}/monitoring-notice-acknowledgement`,
      { method: "POST", body: { notice_version: noticeVersion } }
    ),
  listMine: (params: { limit?: number; offset?: number } = {}) =>
    apiRequest<PaginatedResponse<StudentMonitoringSession>>(
      withQuery("/me/monitoring-sessions", {
        limit: params.limit,
        offset: params.offset,
      })
    ),
  listForExamSession: (
    examSessionId: string,
    params: { limit?: number; offset?: number } = {}
  ) =>
    apiRequest<PaginatedResponse<MonitoringSession>>(
      withQuery(`/exam-sessions/${examSessionId}/monitoring-sessions`, {
        limit: params.limit,
        offset: params.offset,
      })
    ),
  get: (id: string) =>
    apiRequest<MonitoringSession>(`/monitoring-sessions/${id}`),
  stop: (id: string) =>
    apiRequest<MonitoringSessionStopResponse>(
      `/monitoring-sessions/${id}/stop`,
      { method: "POST" }
    ),
  submitFrame: async (id: string, frame: Blob) => {
    const form = new FormData();
    form.append("frame", frame, "frame.jpg");
    const headers: Record<string, string> = {};
    if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
    const response = await fetch(
      `${API_BASE_URL}/monitoring-sessions/${id}/frame`,
      { method: "POST", headers, body: form }
    );
    if (!response.ok) {
      let message = response.statusText || "Request failed";
      try {
        const data = (await response.json()) as ApiErrorBody;
        message = data.error?.message || data.detail || message;
      } catch {
        // ignore
      }
      if (response.status === 401) notifyUnauthorized();
      const apiError = new ApiError(message, response.status);
      if (response.status === 429) {
        apiError.retryAfter = response.headers.get("retry-after");
      }
      throw apiError;
    }
    return (await response.json()) as Record<string, unknown>;
  },
  submitAudio: (id: string, level: number) =>
    apiRequest<{ recorded_events: string[] }>(
      `/monitoring-sessions/${id}/audio`,
      { method: "POST", body: { level } }
    ),
  recordClientEvent: (
    id: string,
    eventType: "TAB_SWITCH" | "WINDOW_BLUR" | "FOCUS_LOSS",
    description?: string
  ) =>
    apiRequest<{ recorded_events: string[] }>(
      `/monitoring-sessions/${id}/client-event`,
      {
        method: "POST",
        body: { event_type: eventType, description },
      }
    ),
  uploadScreenRecordingChunk: async (id: string, chunk: Blob) => {
    const form = new FormData();
    form.append("chunk", chunk, "chunk.webm");
    const headers: Record<string, string> = {};
    if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
    let response: Response;
    try {
      response = await fetch(
        `${API_BASE_URL}/monitoring-sessions/${id}/screen-recording`,
        { method: "POST", headers, body: form }
      );
    } catch {
      throw new ApiError(
        "Cannot reach the API server. Check that the backend is running.",
        0,
        "network_error"
      );
    }
    if (!response.ok) {
      let message = response.statusText || "Request failed";
      try {
        const data = (await response.json()) as ApiErrorBody;
        message = data.error?.message || data.detail || message;
      } catch {
        // ignore
      }
      if (response.status === 401) notifyUnauthorized();
      throw new ApiError(message, response.status);
    }
    return (await response.json()) as {
      size: number;
      recording_available: boolean;
    };
  },
  downloadReport: (id: string, format: "html" | "pdf") =>
    apiBlobRequest(
      `/monitoring-sessions/${id}/report?format=${format}`
    ),
  downloadScreenRecording: (id: string) =>
    apiBlobRequest(`/monitoring-sessions/${id}/screen-recording`),
  getLiveFrameBlob: async (id: string): Promise<Blob | null> => {
    const headers = new Headers();
    if (accessToken) {
      headers.set("Authorization", `Bearer ${accessToken}`);
    }
    const response = await fetch(
      `${API_BASE_URL}/monitoring-sessions/${id}/live-frame`,
      { headers, cache: "no-store" }
    );
    if (response.status === 401) {
      notifyUnauthorized();
      return null;
    }
    if (!response.ok || response.status === 204) return null;
    return response.blob();
  },
  listEvents: (id: string, params: ListMonitoringEventsParams = {}) =>
    apiRequest<PaginatedResponse<MonitoringEvent>>(
      withQuery(`/monitoring-sessions/${id}/events`, {
        limit: params.limit,
        offset: params.offset,
        event_type: params.event_type,
        review_status:
          params.review_status && params.review_status !== "all"
            ? params.review_status
            : undefined,
        prioritize_unreviewed: params.prioritize_unreviewed
          ? "true"
          : undefined,
      })
    ),
  listReviews: (id: string, params: { limit?: number; offset?: number } = {}) =>
    apiRequest<PaginatedResponse<SupervisorReview>>(
      withQuery(`/monitoring-sessions/${id}/reviews`, {
        limit: params.limit,
        offset: params.offset,
      })
    ),
  createReview: (
    id: string,
    payload: {
      decision: "no_issue" | "needs_attention" | "inconclusive";
      monitoring_event_id?: string | null;
      notes?: string | null;
    }
  ) =>
    apiRequest<SupervisorReview>(`/monitoring-sessions/${id}/reviews`, {
      method: "POST",
      body: payload,
    }),
};

export interface RetentionPolicyCreateInput {
  record_category: string;
  retention_duration_days: number | null;
  policy_version: string;
  legal_hold_supported: boolean;
}

export const retentionApi = {
  list: () => apiRequest<RetentionPolicy[]>("/retention-policies"),
  create: (payload: RetentionPolicyCreateInput) =>
    apiRequest<RetentionPolicy>("/retention-policies", {
      method: "POST",
      body: payload,
    }),
  update: (id: string, payload: Partial<RetentionPolicyCreateInput>) =>
    apiRequest<RetentionPolicy>(`/retention-policies/${id}`, {
      method: "PATCH",
      body: payload,
    }),
  approve: (id: string, payload: { effective_date?: string | null } = {}) =>
    apiRequest<RetentionPolicy>(`/retention-policies/${id}/approve`, {
      method: "POST",
      body: payload,
    }),
  activate: (id: string) =>
    apiRequest<RetentionPolicy>(`/retention-policies/${id}/activate`, {
      method: "POST",
    }),
  deactivate: (id: string) =>
    apiRequest<RetentionPolicy>(`/retention-policies/${id}/deactivate`, {
      method: "POST",
    }),
  revoke: (id: string) =>
    apiRequest<RetentionPolicy>(`/retention-policies/${id}/revoke`, {
      method: "POST",
    }),
  evaluateAll: () =>
    apiRequest<RetentionDryRunReport[]>("/retention-policies/evaluate", {
      method: "POST",
    }),
};
