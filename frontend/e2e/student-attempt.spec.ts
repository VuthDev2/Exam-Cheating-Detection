import { expect, test } from "./fixtures/auth.fixture";
import { loadManifest } from "./fixtures/data.fixture";
import type { ResourceTracker } from "./fixtures/cleanup.fixture";
import { createEligibleAttemptSetup } from "./fixtures/exam-workflow";
import type { APIRequestContext, Page } from "@playwright/test";

test.use({ trace: "off", screenshot: "off" });

const manifest = loadManifest();
const API = "http://127.0.0.1:8000/api/v1";

async function apiLogin(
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

function authHeaders(token: string) {
  return { Authorization: `Bearer ${token}` };
}

async function navTo(page: Page, label: string) {
  const navigation = page.getByRole("navigation", { name: "Primary navigation" });
  await navigation.getByRole("link", { name: label }).click();
}

async function createAttemptExam(
  request: APIRequestContext,
  adminToken: string,
  studentId: string,
  suffix: string,
  resources: ResourceTracker,
  withQuestions: boolean
) {
  const headers = authHeaders(adminToken);
  const examRes = await request.post(`${API}/exams`, {
    data: {
      title: `E2E Attempt ${suffix} ${Date.now()}`,
      description: "Synthetic attempt workflow exam",
      duration_minutes: 30,
      status: "draft",
    },
    headers,
  });
  if (!examRes.ok()) {
    throw new Error(`exam create failed: ${examRes.status()} ${await examRes.text()}`);
  }
  const exam = await examRes.json();
  resources.track({
    type: "exam",
    id: exam.id,
    created_by: manifest.adminUserId,
  });

  let questionId = "";
  let optionAId = "";
  let optionBId = "";
  if (withQuestions) {
    const qRes = await request.post(`${API}/exams/${exam.id}/questions`, {
      data: {
        question_type: "multiple_choice",
        prompt: "Which color is the sky?",
        marks: 2,
        position: 1,
        is_required: true,
      },
      headers,
    });
    if (!qRes.ok()) {
      throw new Error(`question create failed: ${qRes.status()} ${await qRes.text()}`);
    }
    const question = await qRes.json();
    questionId = question.id;
    const optARes = await request.post(
      `${API}/exams/${exam.id}/questions/${question.id}/options`,
      { data: { option_text: "Blue", position: 1 }, headers }
    );
    const optBRes = await request.post(
      `${API}/exams/${exam.id}/questions/${question.id}/options`,
      { data: { option_text: "Green", position: 2 }, headers }
    );
    if (!optARes.ok() || !optBRes.ok()) {
      throw new Error("option create failed");
    }
    const optA = await optARes.json();
    const optB = await optBRes.json();
    optionAId = optA.id;
    optionBId = optB.id;
    const answerRes = await request.post(
      `${API}/exams/${exam.id}/questions/${question.id}/correct-answer`,
      { data: { correct_option_ids: [optA.id] }, headers }
    );
    if (!answerRes.ok()) {
      throw new Error(`answer key create failed: ${answerRes.status()} ${await answerRes.text()}`);
    }
  }

  const publish = await request.patch(`${API}/exams/${exam.id}`, {
    data: { status: "published" },
    headers,
  });
  if (!publish.ok()) {
    throw new Error(`publish failed: ${publish.status()} ${await publish.text()}`);
  }

  const now = Date.now();
  const sessionRes = await request.post(`${API}/exam-sessions`, {
    data: {
      exam_id: exam.id,
      scheduled_start: new Date(now - 5 * 60 * 1000).toISOString(),
      scheduled_end: new Date(now + 2 * 60 * 60 * 1000).toISOString(),
    },
    headers,
  });
  if (!sessionRes.ok()) {
    throw new Error(`session create failed: ${sessionRes.status()} ${await sessionRes.text()}`);
  }
  const examSession = await sessionRes.json();
  resources.track({ type: "exam_session", id: examSession.id, exam_id: exam.id });

  const assignRes = await request.post(
    `${API}/exam-sessions/${examSession.id}/participants`,
    { data: { student_id: studentId }, headers }
  );
  if (!assignRes.ok()) {
    throw new Error(`assign failed: ${assignRes.status()} ${await assignRes.text()}`);
  }
  const participant = await assignRes.json();
  resources.track({
    type: "participant",
    id: participant.id,
    exam_session_id: examSession.id,
    student_id: studentId,
  });
  const participantId = participant.id as string;

  const startRes = await request.post(
    `${API}/exam-sessions/${examSession.id}/start`,
    { headers }
  );
  if (!startRes.ok()) {
    throw new Error(`start failed: ${startRes.status()} ${await startRes.text()}`);
  }

  return {
    examId: exam.id,
    sessionId: examSession.id as string,
    participantId,
    questionId,
    optionAId,
    optionBId,
  };
}

test.describe.serial("Student attempt workflow (EX-6)", () => {
  test("student starts, answers, autosaves, reloads, submits, and stays read-only", async ({
    page,
    request,
    loginAsRole,
    credentials,
    resources,
  }) => {
    test.setTimeout(120_000);
    const adminToken = await apiLogin(
      request,
      credentials.admin.email,
      credentials.admin.password
    );
    const studentToken = await apiLogin(
      request,
      credentials.studentA.email,
      credentials.studentA.password
    );
    const setup = await createAttemptExam(
      request,
      adminToken,
      manifest.studentAUserId,
      "eligible",
      resources,
      true
    );

    await loginAsRole(page, "studentA");
    // Open the eligible exam through the existing student navigation.
    await navTo(page, "My exams");
    await page
      .locator(`a[href="/student/exams/${setup.sessionId}"]`)
      .first()
      .click();
    await expect(page).toHaveURL(
      new RegExp(`/student/exams/${setup.sessionId}$`)
    );

    // Acknowledge notice, join, and start monitoring through the workflow.
    const acknowledge = page.getByRole("checkbox", { name: /acknowledge/i });
    if (!(await acknowledge.isChecked())) {
      await expect(acknowledge).toBeEnabled();
      await acknowledge.click();
    }
    await page.getByRole("button", { name: "Join exam session" }).click();
    await expect(page.getByText("Joined exam session.").first()).toBeVisible();
    await expect(
      page.getByRole("button", { name: /Start monitoring/i })
    ).toBeEnabled();
    await page.getByRole("button", { name: /Start monitoring/i }).click();
    await expect(
      page.getByText("Monitoring session ready.").first()
    ).toBeVisible();

    // Track the monitoring session created by the UI so cleanup can delete it.
    const contextRes = await request.get(
      `${API}/exam-sessions/${setup.sessionId}/student-context`,
      { headers: authHeaders(studentToken) }
    );
    expect(contextRes.ok()).toBeTruthy();
    const context = await contextRes.json();
    const monitoringSessionId = context.monitoring?.id;
    expect(monitoringSessionId).toBeTruthy();
    resources.track({
      type: "monitoring_session_artifacts",
      monitoring_session_id: monitoringSessionId,
      participant_id: setup.participantId,
    });
    resources.track({
      type: "monitoring_session",
      id: monitoringSessionId,
      participant_id: setup.participantId,
    });

    // The attempt link is now shown and opens the attempt route.
    const attemptLink = page.getByRole("link", { name: "Start exam" });
    await expect(attemptLink).toBeVisible();
    await attemptLink.click();
    await expect(page).toHaveURL(
      new RegExp(`/student/exams/${setup.sessionId}/attempt$`)
    );

    // Fresh attempt start state: Start exam button appears, not a 404 error.
    await page.getByRole("button", { name: "Start exam" }).click();
    await expect(
      page.getByText("Which color is the sky?")
    ).toBeVisible();

    // Select an answer and wait for autosave.
    await page.getByRole("radio", { name: /Blue/ }).click();
    await expect(page.getByText("Saved", { exact: true }).first()).toBeVisible();

    // Refresh restores the saved answer.
    await page.reload();
    await expect(page.getByText("Which color is the sky?")).toBeVisible();
    await expect(page.getByRole("radio", { name: /Blue/ })).toBeChecked();

    // Submit and check the receipt and final state.
    await page.getByRole("button", { name: "Submit exam" }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Submit", exact: true })
      .click();
    await expect(page.getByText(/finalized \(submitted\)/)).toBeVisible();
    await expect(page.getByText("Status: submitted")).toBeVisible();

    // Refresh keeps the attempt finalized and read-only.
    await page.reload();
    await expect(page.getByText(/finalized \(submitted\)/)).toBeVisible();
    await expect(page.getByText("Status: submitted")).toBeVisible();
    await expect(page.getByRole("radio", { name: /Blue/ })).toBeDisabled();
    await expect(
      page.getByRole("button", { name: "Submit exam" })
    ).toHaveCount(0);

    // Further answer changes are rejected by the server.
    const changeRes = await request.put(
      `${API}/exam-sessions/${setup.sessionId}/attempt/answers/${setup.questionId}`,
      {
        data: { selected_option_ids: [setup.optionBId] },
        headers: authHeaders(studentToken),
      }
    );
    expect(changeRes.status()).toBe(409);
  });

  test("expired attempt shows clear expiry feedback and expires on submit", async ({
    page,
    request,
    loginAsRole,
    credentials,
    resources,
  }) => {
    test.setTimeout(120_000);
    const adminToken = await apiLogin(
      request,
      credentials.admin.email,
      credentials.admin.password
    );
    const studentToken = await apiLogin(
      request,
      credentials.studentA.email,
      credentials.studentA.password
    );
    const setup = await createEligibleAttemptSetup(request, {
      adminToken,
      studentToken,
      studentUserId: manifest.studentAUserId,
      adminUserId: manifest.adminUserId,
      resources,
      suffix: "expired attempt",
      sessionEndOffsetMs: 8_000,
    });
    expect(setup.attemptId).toBeTruthy();

    // Wait until the scheduled session end (and capped attempt deadline) passes.
    await new Promise((resolve) => setTimeout(resolve, 9_500));

    await loginAsRole(page, "studentA");
    await page.goto(`/student/exams/${setup.sessionId}/attempt`);
    await expect(page.getByText("Which color is the sky?")).toBeVisible();

    // The server rejects an answer saved after the deadline. The UI explains
    // the expiry and locks the answer controls.
    await page.getByRole("radio", { name: /Blue/ }).click();
    await expect(page.getByText(/Time is up/i).first()).toBeVisible({
      timeout: 10_000,
    });
    await expect(page.getByRole("radio", { name: /Blue/ })).toBeDisabled();

    // Submitting after the deadline records an expired attempt. The receipt
    // and the read-only state persist after a refresh.
    await page.reload();
    await page.getByRole("button", { name: "Submit exam" }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Submit", exact: true })
      .click();
    await expect(page.getByText(/finalized \(expired\)/i)).toBeVisible();
    await expect(page.getByText("Status: expired")).toBeVisible();
    await expect(page.getByRole("radio", { name: /Blue/ })).toBeDisabled();
    await page.reload();
    await expect(page.getByText(/finalized \(expired\)/i)).toBeVisible();
    await expect(page.getByText("Status: expired")).toBeVisible();
    await expect(page.getByRole("radio", { name: /Blue/ })).toBeDisabled();
    await expect(
      page.getByRole("button", { name: "Submit exam" })
    ).toHaveCount(0);
  });

  test("ineligible student cannot bypass workflow by opening the attempt URL directly", async ({
    page,
    request,
    loginAsRole,
    credentials,
    resources,
  }) => {
    test.setTimeout(90_000);
    const adminToken = await apiLogin(
      request,
      credentials.admin.email,
      credentials.admin.password
    );
    const studentToken = await apiLogin(
      request,
      credentials.studentA.email,
      credentials.studentA.password
    );
    // Session is running and assigned, but the student has not joined,
    // acknowledged the notice, or started monitoring.
    const setup = await createAttemptExam(
      request,
      adminToken,
      manifest.studentAUserId,
      "ineligible",
      resources,
      true
    );

    // Backend rejects a direct attempt start.
    const directStart = await request.post(
      `${API}/exam-sessions/${setup.sessionId}/attempt`,
      { headers: authHeaders(studentToken) }
    );
    expect(directStart.status()).toBe(409);

    await loginAsRole(page, "studentA");
    await page.goto(`/student/exams/${setup.sessionId}/attempt`);
    await expect(
      page.getByText(/Join the exam session/i)
    ).toBeVisible();
    await expect(
      page.getByRole("button", { name: "Start exam" })
    ).not.toBeVisible();
    await expect(
      page.getByText("Which color is the sky?")
    ).not.toBeVisible();
  });
});
