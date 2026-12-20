import type {
  ApiErrorBody,
  Exam,
  ExamSession,
  ExamStatus,
  LoginRequest,
  LoginResponse,
  MonitoringEvent,
  MonitoringEventType,
  MonitoringSession,
  PaginatedResponse,
  Participant,
  ParticipantJoinStatus,
  Role,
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

  constructor(message: string, status: number, code?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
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
    try {
      const data = (await response.json()) as ApiErrorBody;
      message = data.error?.message || data.detail || message;
      code = data.error?.code;
    } catch {
      // Response had no JSON body.
    }
    if (response.status === 401 && auth) {
      notifyUnauthorized();
    }
    throw new ApiError(message, response.status, code);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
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
  status?: "scheduled" | "running" | "finished" | "cancelled";
}

export interface ExamSessionUpdateInput {
  scheduled_start?: string;
  scheduled_end?: string;
  status?: "scheduled" | "running" | "finished" | "cancelled";
  started_at?: string | null;
  ended_at?: string | null;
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
  remove: (id: string) =>
    apiRequest<void>(`/exam-sessions/${id}`, { method: "DELETE" }),
  mySessions: () => apiRequest<ExamSession[]>("/me/exam-sessions"),
  join: (sessionId: string) =>
    apiRequest<Participant>(`/exam-sessions/${sessionId}/join`, {
      method: "POST",
    }),
  submit: (sessionId: string) =>
    apiRequest<Participant>(`/exam-sessions/${sessionId}/submit`, {
      method: "POST",
    }),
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

export interface ListMonitoringEventsParams {
  limit?: number;
  offset?: number;
  event_type?: MonitoringEventType;
}

export interface MonitoringSessionStopResponse {
  monitoring_session: MonitoringSession;
  worker_available: boolean;
  worker_state: string;
  result: string;
}

export interface MonitoringSessionStartResponse {
  monitoring_session: MonitoringSession;
  worker_available: boolean;
  worker_state: string;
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
    apiRequest<PaginatedResponse<MonitoringSession>>(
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
      throw new ApiError(message, response.status);
    }
    return (await response.json()) as Record<string, unknown>;
  },
  listEvents: (id: string, params: ListMonitoringEventsParams = {}) =>
    apiRequest<PaginatedResponse<MonitoringEvent>>(
      withQuery(`/monitoring-sessions/${id}/events`, {
        limit: params.limit,
        offset: params.offset,
        event_type: params.event_type,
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
