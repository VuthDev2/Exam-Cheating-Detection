/* eslint-disable @typescript-eslint/no-explicit-any */
import type { APIRequestContext } from "@playwright/test";
import type { ResourceTracker } from "./cleanup.fixture";

export const API = "http://127.0.0.1:8000/api/v1";

export function authHeaders(token: string) {
  return { Authorization: `Bearer ${token}` };
}

export async function apiLogin(
  request: APIRequestContext,
  email: string,
  password: string
): Promise<string> {
  const res = await request.post(`${API}/auth/login`, {
    data: { email, password },
  });
  if (!res.ok()) {
    throw new Error(`login failed: ${res.status()} ${await res.text()}`);
  }
  return (await res.json()).access_token;
}

async function requireOk(
  res: Awaited<ReturnType<APIRequestContext["post"]>>,
  label: string
): Promise<any> {
  if (!res.ok()) {
    throw new Error(`${label} failed: ${res.status()} ${await res.text()}`);
  }
  return await res.json();
}

export type ExamQuestionSetup = {
  id: string;
  type: string;
  prompt: string;
  marks: number;
  options: Record<string, string>;
  correctOptionIds: string[];
};

export type ExamSetup = {
  examId: string;
  title: string;
  sessionId: string;
  participantId: string;
  monitoringSessionId: string;
  attemptId: string;
  questions: ExamQuestionSetup[];
  questionByType: (type: string) => ExamQuestionSetup;
};

async function createQuestion(
  request: APIRequestContext,
  token: string,
  examId: string,
  payload: {
    question_type: string;
    prompt: string;
    marks: number;
    position: number;
    is_required?: boolean;
  }
): Promise<ExamQuestionSetup> {
  const headers = authHeaders(token);
  const created = await requireOk(
    await request.post(`${API}/exams/${examId}/questions`, {
      data: { ...payload, is_required: payload.is_required ?? true },
      headers,
    }),
    `create question ${payload.prompt}`
  );
  const question: ExamQuestionSetup = {
    id: created.id,
    type: payload.question_type,
    prompt: payload.prompt,
    marks: payload.marks,
    options: {},
    correctOptionIds: [],
  };
  return question;
}

async function addOption(
  request: APIRequestContext,
  token: string,
  examId: string,
  question: ExamQuestionSetup,
  text: string,
  position: number
) {
  const option = await requireOk(
    await request.post(
      `${API}/exams/${examId}/questions/${question.id}/options`,
      {
        data: { option_text: text, position },
        headers: authHeaders(token),
      }
    ),
    `create option ${text}`
  );
  question.options[text] = option.id;
  return option.id;
}

async function saveCorrectAnswer(
  request: APIRequestContext,
  token: string,
  examId: string,
  questionId: string,
  data: Record<string, unknown>
) {
  await requireOk(
    await request.post(
      `${API}/exams/${examId}/questions/${questionId}/correct-answer`,
      { data, headers: authHeaders(token) }
    ),
    "save correct answer"
  );
}

export async function createDraftExamWithQuestions(
  request: APIRequestContext,
  adminToken: string,
  resources: ResourceTracker,
  adminUserId: string,
  suffix: string
): Promise<{ examId: string; title: string; questions: ExamQuestionSetup[] }> {
  const headers = authHeaders(adminToken);
  const title = `E2E EX7 ${suffix} ${Date.now()}`;
  const exam = await requireOk(
    await request.post(`${API}/exams`, {
      data: {
        title,
        description: "Synthetic EX-7 workflow exam",
        duration_minutes: 30,
        status: "draft",
      },
      headers,
    }),
    "create exam"
  );
  resources.track({ type: "exam", id: exam.id, created_by: adminUserId });

  const questions: ExamQuestionSetup[] = [];

  const mc = await createQuestion(request, adminToken, exam.id, {
    question_type: "multiple_choice",
    prompt: "Which color is the sky?",
    marks: 2,
    position: 1,
  });
  await addOption(request, adminToken, exam.id, mc, "Blue", 1);
  await addOption(request, adminToken, exam.id, mc, "Green", 2);
  await addOption(request, adminToken, exam.id, mc, "Red", 3);
  mc.correctOptionIds = [mc.options.Blue];
  await saveCorrectAnswer(request, adminToken, exam.id, mc.id, {
    correct_option_ids: mc.correctOptionIds,
    requires_manual_grading: false,
  });
  questions.push(mc);

  const ms = await createQuestion(request, adminToken, exam.id, {
    question_type: "multiple_select",
    prompt: "Select all even numbers.",
    marks: 3,
    position: 2,
  });
  await addOption(request, adminToken, exam.id, ms, "Two", 1);
  await addOption(request, adminToken, exam.id, ms, "Three", 2);
  await addOption(request, adminToken, exam.id, ms, "Four", 3);
  ms.correctOptionIds = [ms.options.Two, ms.options.Four];
  await saveCorrectAnswer(request, adminToken, exam.id, ms.id, {
    correct_option_ids: ms.correctOptionIds,
    requires_manual_grading: false,
  });
  questions.push(ms);

  const tf = await createQuestion(request, adminToken, exam.id, {
    question_type: "true_false",
    prompt: "Water boils at 100 degrees Celsius.",
    marks: 1,
    position: 3,
  });
  await addOption(request, adminToken, exam.id, tf, "True", 1);
  await addOption(request, adminToken, exam.id, tf, "False", 2);
  tf.correctOptionIds = [tf.options.True];
  await saveCorrectAnswer(request, adminToken, exam.id, tf.id, {
    correct_option_ids: tf.correctOptionIds,
    requires_manual_grading: false,
  });
  questions.push(tf);

  const short = await createQuestion(request, adminToken, exam.id, {
    question_type: "short_answer",
    prompt: "What is the capital of France?",
    marks: 2,
    position: 4,
  });
  await saveCorrectAnswer(request, adminToken, exam.id, short.id, {
    accepted_text_answers: ["Paris", "paris"],
    requires_manual_grading: false,
  });
  questions.push(short);

  const unanswered = await createQuestion(request, adminToken, exam.id, {
    question_type: "multiple_choice",
    prompt: "Which planet is the largest?",
    marks: 4,
    position: 5,
    is_required: false,
  });
  await addOption(request, adminToken, exam.id, unanswered, "Jupiter", 1);
  await addOption(request, adminToken, exam.id, unanswered, "Mars", 2);
  unanswered.correctOptionIds = [unanswered.options.Jupiter];
  await saveCorrectAnswer(request, adminToken, exam.id, unanswered.id, {
    correct_option_ids: unanswered.correctOptionIds,
    requires_manual_grading: false,
  });
  questions.push(unanswered);

  const long = await createQuestion(request, adminToken, exam.id, {
    question_type: "long_answer",
    prompt: "Explain why the sky is blue.",
    marks: 5,
    position: 6,
  });
  await saveCorrectAnswer(request, adminToken, exam.id, long.id, {
    requires_manual_grading: true,
  });
  questions.push(long);

  return { examId: exam.id, title, questions };
}

export async function publishExam(
  request: APIRequestContext,
  adminToken: string,
  examId: string
) {
  await requireOk(
    await request.patch(`${API}/exams/${examId}`, {
      data: { status: "published" },
      headers: authHeaders(adminToken),
    }),
    "publish exam"
  );
}

export async function createEligibleAttemptSetup(
  request: APIRequestContext,
  options: {
    adminToken: string;
    studentToken: string;
    studentUserId: string;
    adminUserId: string;
    resources: ResourceTracker;
    suffix: string;
    withQuestions?: boolean;
    startAttempt?: boolean;
    sessionEndOffsetMs?: number;
  }
): Promise<ExamSetup> {
  const {
    adminToken,
    studentToken,
    studentUserId,
    adminUserId,
    resources,
    suffix,
  } = options;
  const created = await createDraftExamWithQuestions(
    request,
    adminToken,
    resources,
    adminUserId,
    suffix
  );
  await publishExam(request, adminToken, created.examId);

  const now = Date.now();
  const headers = authHeaders(adminToken);
  const examSession = await requireOk(
    await request.post(`${API}/exam-sessions`, {
      data: {
        exam_id: created.examId,
        scheduled_start: new Date(now - 5 * 60 * 1000).toISOString(),
        scheduled_end: new Date(
          now + (options.sessionEndOffsetMs ?? 2 * 60 * 60 * 1000)
        ).toISOString(),
      },
      headers,
    }),
    "create exam session"
  );
  resources.track({
    type: "exam_session",
    id: examSession.id,
    exam_id: created.examId,
  });
  await requireOk(
    await request.post(`${API}/exam-sessions/${examSession.id}/start`, {
      headers,
    }),
    "start exam session"
  );
  const participant = await requireOk(
    await request.post(`${API}/exam-sessions/${examSession.id}/participants`, {
      data: { student_id: studentUserId },
      headers,
    }),
    "assign participant"
  );
  resources.track({
    type: "participant",
    id: participant.id,
    exam_session_id: examSession.id,
    student_id: studentUserId,
  });

  const studentHeaders = authHeaders(studentToken);
  await requireOk(
    await request.post(`${API}/exam-sessions/${examSession.id}/join`, {
      headers: studentHeaders,
    }),
    "join exam session"
  );
  await requireOk(
    await request.post(
      `${API}/exam-sessions/${examSession.id}/monitoring-notice-acknowledgement`,
      { data: { notice_version: "1" }, headers: studentHeaders }
    ),
    "acknowledge monitoring notice"
  );
  const monitoring = await requireOk(
    await request.post(
      `${API}/exam-sessions/${examSession.id}/monitoring-session`,
      { headers: studentHeaders }
    ),
    "start monitoring session"
  );
  const monitoringSessionId = monitoring.monitoring_session.id as string;
  resources.track({
    type: "monitoring_session_artifacts",
    monitoring_session_id: monitoringSessionId,
    participant_id: participant.id,
  });
  resources.track({
    type: "monitoring_session",
    id: monitoringSessionId,
    participant_id: participant.id,
  });

  let attemptId = "";
  if (options.startAttempt !== false) {
    const attempt = await requireOk(
      await request.post(`${API}/exam-sessions/${examSession.id}/attempt`, {
        headers: studentHeaders,
      }),
      "start exam attempt"
    );
    attemptId = attempt.id;
  }

  return {
    examId: created.examId,
    title: created.title,
    sessionId: examSession.id,
    participantId: participant.id,
    monitoringSessionId,
    attemptId,
    questions: created.questions,
    questionByType: (type: string) => {
      const found = created.questions.find((item) => item.type === type);
      if (!found) throw new Error(`Question type not found: ${type}`);
      return found;
    },
  };
}

export async function saveAnswer(
  request: APIRequestContext,
  studentToken: string,
  sessionId: string,
  questionId: string,
  payload: { selected_option_ids?: string[] | null; text_answer?: string | null }
) {
  await requireOk(
    await request.put(
      `${API}/exam-sessions/${sessionId}/attempt/answers/${questionId}`,
      { data: payload, headers: authHeaders(studentToken) }
    ),
    `save answer ${questionId}`
  );
}

export async function saveScenarioAnswers(
  request: APIRequestContext,
  studentToken: string,
  setup: ExamSetup
) {
  const byPrompt = new Map(setup.questions.map((q) => [q.prompt, q]));
  const mc = byPrompt.get("Which color is the sky?")!;
  await saveAnswer(request, studentToken, setup.sessionId, mc.id, {
    selected_option_ids: [mc.options.Blue],
  });
  const ms = byPrompt.get("Select all even numbers.")!;
  await saveAnswer(request, studentToken, setup.sessionId, ms.id, {
    selected_option_ids: [ms.options.Two, ms.options.Four],
  });
  const tf = byPrompt.get("Water boils at 100 degrees Celsius.")!;
  await saveAnswer(request, studentToken, setup.sessionId, tf.id, {
    selected_option_ids: [tf.options.True],
  });
  const short = byPrompt.get("What is the capital of France?")!;
  await saveAnswer(request, studentToken, setup.sessionId, short.id, {
    text_answer: "  pArIs  ",
  });
  // Intentionally leave "Which planet is the largest?" unanswered.
  const long = byPrompt.get("Explain why the sky is blue.")!;
  await saveAnswer(request, studentToken, setup.sessionId, long.id, {
    text_answer: "Blue light scatters more in the atmosphere.",
  });
}

export async function submitAttempt(
  request: APIRequestContext,
  studentToken: string,
  sessionId: string
) {
  return requireOk(
    await request.post(`${API}/exam-sessions/${sessionId}/attempt/submit`, {
      headers: authHeaders(studentToken),
    }),
    "submit attempt"
  );
}

export async function autoGrade(
  request: APIRequestContext,
  adminToken: string,
  attemptId: string
) {
  return requireOk(
    await request.post(`${API}/exam-attempts/${attemptId}/grade`, {
      headers: authHeaders(adminToken),
    }),
    "auto grade attempt"
  );
}

export async function finalizeAndPublish(
  request: APIRequestContext,
  adminToken: string,
  attemptId: string
) {
  await requireOk(
    await request.post(`${API}/exam-attempts/${attemptId}/finalize`, {
      headers: authHeaders(adminToken),
    }),
    "finalize result"
  );
  await requireOk(
    await request.post(`${API}/exam-attempts/${attemptId}/publish`, {
      headers: authHeaders(adminToken),
    }),
    "publish result"
  );
}

export async function fetchJson<T>(
  request: APIRequestContext,
  token: string,
  path: string
): Promise<T> {
  const res = await request.get(`${API}${path}`, {
    headers: authHeaders(token),
  });
  return requireOk(res, `GET ${path}`);
}
