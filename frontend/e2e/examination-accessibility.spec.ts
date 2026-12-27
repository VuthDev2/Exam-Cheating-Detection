/* eslint-disable @typescript-eslint/no-explicit-any */
import { expect, test } from "./fixtures/auth.fixture";
import { loadManifest } from "./fixtures/data.fixture";
import type { ResourceTracker } from "./fixtures/cleanup.fixture";
import { API as WORKFLOW_API, authHeaders, createEligibleAttemptSetup } from "./fixtures/exam-workflow";
import type { Page } from "@playwright/test";

const manifest = loadManifest();

type AxeViolation = { id: string; impact: string | null; description: string; nodes: { length: number }[] };
type AxeWindow = Window & { axe?: { run: (doc: Document, options: unknown) => Promise<{ violations: AxeViolation[] }> } };

async function runAxe(page: Page) {
  await page.addScriptTag({ path: require.resolve("axe-core") });
  return page.evaluate(async () => {
    const axeWindow = window as unknown as AxeWindow;
    const results = await axeWindow.axe!.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] } });
    return results.violations.map((v) => ({ id: v.id, impact: v.impact, description: v.description, nodes: v.nodes.length, targets: v.nodes.map((n: any) => n.target), html: v.nodes.map((n: any) => n.html) }));
  });
}

function serious(violations: { impact: string | null }[]) {
  return violations.filter((v) => v.impact === "critical" || v.impact === "serious");
}

async function apiLogin(request: any, email: string, password: string): Promise<string> {
  const res = await request.post("http://127.0.0.1:8000/api/v1/auth/login", { data: { email, password } });
  if (!res.ok()) throw new Error(`login failed: ${res.status()} ${await res.text()}`);
  return (await res.json()).access_token;
}

const API = "http://127.0.0.1:8000/api/v1";

async function parseAccounts() {
  const fs = await import("node:fs");
  const path = await import("node:path");
  const accountsPath = process.env.E2E_ACCOUNTS_FILE || path.resolve(process.cwd(), "..", "backend", ".env.e2e.accounts");
  const values: Record<string, string> = {};
  for (const rawLine of fs.readFileSync(accountsPath, "utf8").split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith("#") || !line.includes("=")) continue;
    const [key, ...rest] = line.split("=");
    values[key.trim()] = rest.join("=").trim();
  }
  return values;
}

async function createGradingScenario(request: any, resources: ResourceTracker) {
  const values = await parseAccounts();
  const adminToken = await apiLogin(request, values.E2E_ADMIN_EMAIL, values.E2E_ADMIN_PASSWORD);
  const adminUserId = values.E2E_ADMIN_USER_ID;
  const studentEmail = values.E2E_STUDENT_A_EMAIL_ACTUAL || values.E2E_STUDENT_A_EMAIL;
  const studentPassword = values.E2E_STUDENT_A_PASSWORD;
  const studentToken = await apiLogin(request, studentEmail, studentPassword);
  const studentMe = await request.get(`${API}/auth/me`, { headers: { Authorization: `Bearer ${studentToken}` } });
  const studentId = (await studentMe.json()).id;

  const examRes = await request.post(`${API}/exams`, {
    data: { title: `Axe grading ${Date.now()}`, description: "axe", scheduled_start: new Date(Date.now() - 5 * 60 * 1000).toISOString(), scheduled_end: new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString(), duration_minutes: 30, status: "draft" },
    headers: { Authorization: `Bearer ${adminToken}` },
  });
  const exam = await examRes.json();
  resources.track({ type: "exam", id: exam.id, created_by: adminUserId });
  const qRes = await request.post(`${API}/exams/${exam.id}/questions`, {
    data: { question_type: "long_answer", prompt: "Axe long answer", marks: 5, position: 1, is_required: true },
    headers: { Authorization: `Bearer ${adminToken}` },
  });
  const q = await qRes.json();
  await request.post(`${API}/exams/${exam.id}/questions/${q.id}/correct-answer`, {
    data: { correct_text_answer: "reference", requires_manual_grading: true },
    headers: { Authorization: `Bearer ${adminToken}` },
  });
  await request.patch(`${API}/exams/${exam.id}`, { data: { status: "published" }, headers: { Authorization: `Bearer ${adminToken}` } });

  const sessionRes = await request.post(`${API}/exam-sessions`, {
    data: { exam_id: exam.id, scheduled_start: new Date(Date.now() - 5 * 60 * 1000).toISOString(), scheduled_end: new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString() },
    headers: { Authorization: `Bearer ${adminToken}` },
  });
  const session = await sessionRes.json();
  resources.track({ type: "exam_session", id: session.id, exam_id: exam.id });
  const partRes = await request.post(`${API}/exam-sessions/${session.id}/participants`, { data: { student_id: studentId }, headers: { Authorization: `Bearer ${adminToken}` } });
  if (!partRes.ok()) throw new Error(`participant failed: ${partRes.status()} ${await partRes.text()}`);
  const partBody = await partRes.json();
  if (partBody.student_id !== studentId) throw new Error(`participant mismatch: ${JSON.stringify(partBody)}`);
  resources.track({ type: "participant", id: partBody.id, exam_session_id: session.id, student_id: studentId });
  await request.post(`${API}/exam-sessions/${session.id}/start`, { headers: { Authorization: `Bearer ${adminToken}` } });

  const ackRes = await request.post(`${API}/exam-sessions/${session.id}/monitoring-notice-acknowledgement`, { data: { notice_version: "1" }, headers: { Authorization: `Bearer ${studentToken}` } });
  if (!ackRes.ok()) throw new Error(`ack failed: ${ackRes.status()} ${await ackRes.text()}`);
  const joinRes = await request.post(`${API}/exam-sessions/${session.id}/join`, { headers: { Authorization: `Bearer ${studentToken}` } });
  if (!joinRes.ok()) throw new Error(`join failed: ${joinRes.status()} ${await joinRes.text()}`);
  const monitoringRes = await request.post(`${API}/exam-sessions/${session.id}/monitoring-session`, { headers: { Authorization: `Bearer ${studentToken}` } });
  if (!monitoringRes.ok()) throw new Error(`monitoring failed: ${monitoringRes.status()} ${await monitoringRes.text()}`);
  const monitoringBody = await monitoringRes.json();
  const monitoringSessionId = monitoringBody.monitoring_session?.id;
  if (!monitoringSessionId) throw new Error(`monitoring session missing: ${JSON.stringify(monitoringBody)}`);
  resources.track({ type: "monitoring_session_artifacts", monitoring_session_id: monitoringSessionId, participant_id: partBody.id });
  resources.track({ type: "monitoring_session", id: monitoringSessionId, participant_id: partBody.id });
  const attemptRes = await request.post(`${API}/exam-sessions/${session.id}/attempt`, { headers: { Authorization: `Bearer ${studentToken}` } });
  if (!attemptRes.ok()) throw new Error(`attempt failed: ${attemptRes.status()} ${await attemptRes.text()}`);
  const attempt = await attemptRes.json();
  if (!attempt.id) throw new Error(`attempt missing id: ${JSON.stringify(attempt)}`);
  await request.put(`${API}/exam-sessions/${session.id}/attempt/answers/${q.id}`, { data: { text_answer: "student answer" }, headers: { Authorization: `Bearer ${studentToken}` } });
  await request.post(`${API}/exam-sessions/${session.id}/attempt/submit`, { headers: { Authorization: `Bearer ${studentToken}` } });

  // Grade, finalize, publish for student results coverage.
  await request.put(`${API}/exam-attempts/${attempt.id}/manual-grading/questions/${q.id}`, {
    data: { awarded_marks: 4, feedback: "good" },
    headers: { Authorization: `Bearer ${adminToken}` },
  });
  await request.post(`${API}/exam-sessions/${session.id}/attempts/${attempt.id}/finalize`, { headers: { Authorization: `Bearer ${adminToken}` } });
  await request.post(`${API}/exam-sessions/${session.id}/attempts/${attempt.id}/publish`, { headers: { Authorization: `Bearer ${adminToken}` } });

  return { adminToken, studentToken, attemptId: attempt.id };
}

test.describe("Examination accessibility (axe-core)", () => {
  test("admin exam detail has no serious axe violations", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "admin");
    await page.goto(`/admin/exams/${manifest.examAId}`);
    await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
    const violations = await runAxe(page);
    console.log("admin exam detail axe:", JSON.stringify(violations));
    expect(serious(violations)).toEqual([]);
  });

  test("admin question editor has no serious axe violations", async ({ page, request, loginAsRole, resources }) => {
    const values = await parseAccounts();
    const adminToken = await apiLogin(request, values.E2E_ADMIN_EMAIL, values.E2E_ADMIN_PASSWORD);
    const examRes = await request.post(`${API}/exams`, {
      data: { title: `Axe draft ${Date.now()}`, description: "axe", scheduled_start: new Date(Date.now() - 5 * 60 * 1000).toISOString(), scheduled_end: new Date(Date.now() + 2 * 60 * 60 * 1000).toISOString(), duration_minutes: 30, status: "draft" },
      headers: { Authorization: `Bearer ${adminToken}` },
    });
    const exam = await examRes.json();
    resources.track({ type: "exam", id: exam.id, created_by: values.E2E_ADMIN_USER_ID });
    await loginAsRole(page, "admin");
    await page.goto(`/admin/exams/${exam.id}`);
    await page.getByRole("button", { name: "Add question" }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    const violations = await runAxe(page);
    console.log("question editor axe:", JSON.stringify(violations));
    expect(serious(violations)).toEqual([]);
  });

  test("student session detail has no serious axe violations", async ({ page, request, loginAsRole, resources }) => {
    const values = await parseAccounts();
    const adminToken = await apiLogin(request, values.E2E_ADMIN_EMAIL, values.E2E_ADMIN_PASSWORD);
    const studentEmail = values.E2E_STUDENT_A_EMAIL_ACTUAL || values.E2E_STUDENT_A_EMAIL;
    const studentToken = await apiLogin(request, studentEmail, values.E2E_STUDENT_A_PASSWORD);
    const studentMe = await request.get(`${WORKFLOW_API}/auth/me`, { headers: authHeaders(studentToken) });
    const studentId = (await studentMe.json()).id;
    const setup = await createEligibleAttemptSetup(request, {
      adminToken,
      studentToken,
      studentUserId: studentId,
      adminUserId: values.E2E_ADMIN_USER_ID,
      resources,
      suffix: "axe session detail",
    });
    await loginAsRole(page, "studentA");
    await page.goto(`/student/exams/${setup.sessionId}`);
    await expect(page.getByText(setup.title).first()).toBeVisible();
    const violations = await runAxe(page);
    console.log("student session detail axe:", JSON.stringify(violations));
    expect(serious(violations)).toEqual([]);
  });

  test("student attempt has no serious axe violations", async ({ page, request, loginAsRole, resources }) => {
    const values = await parseAccounts();
    const adminToken = await apiLogin(request, values.E2E_ADMIN_EMAIL, values.E2E_ADMIN_PASSWORD);
    const studentEmail = values.E2E_STUDENT_A_EMAIL_ACTUAL || values.E2E_STUDENT_A_EMAIL;
    const studentToken = await apiLogin(request, studentEmail, values.E2E_STUDENT_A_PASSWORD);
    const studentMe = await request.get(`${WORKFLOW_API}/auth/me`, { headers: authHeaders(studentToken) });
    const studentId = (await studentMe.json()).id;
    const setup = await createEligibleAttemptSetup(request, {
      adminToken,
      studentToken,
      studentUserId: studentId,
      adminUserId: values.E2E_ADMIN_USER_ID,
      resources,
      suffix: "axe attempt",
    });
    await loginAsRole(page, "studentA");
    await page.goto(`/student/exams/${setup.sessionId}/attempt`);
    await expect(page.getByText("Which color is the sky?").first()).toBeVisible();
    const initial = await runAxe(page);
    console.log("student attempt axe:", JSON.stringify(initial));
    expect(serious(initial)).toEqual([]);
    // Scan again with an answered option to cover selected-state semantics.
    await page.getByRole("radio", { name: /Blue/ }).first().click();
    await expect(page.getByText("Saved", { exact: true }).first()).toBeVisible();
    const answered = await runAxe(page);
    console.log("student attempt answered axe:", JSON.stringify(answered));
    expect(serious(answered)).toEqual([]);
  });

  test("manual grading has no serious axe violations", async ({ page, request, loginAsRole, resources }) => {
    const scenario = await createGradingScenario(request, resources);
    await loginAsRole(page, "admin");
    await page.goto(`/admin/grading/${scenario.attemptId}`);
    await expect(page.getByRole("heading", { name: "Manual grading" })).toBeVisible();
    const violations = await runAxe(page);
    console.log("manual grading axe:", JSON.stringify(violations));
    expect(serious(violations)).toEqual([]);
  });

  test("result finalization has no serious axe violations", async ({ page, request, loginAsRole, resources }) => {
    await createGradingScenario(request, resources);
    await loginAsRole(page, "admin");
    await page.goto("/admin/results");
    await expect(page.getByRole("heading", { name: "Result finalization" })).toBeVisible();
    const violations = await runAxe(page);
    console.log("result finalization axe:", JSON.stringify(violations));
    expect(serious(violations)).toEqual([]);
  });

  test("student results has no serious axe violations", async ({ page, request, loginAsRole, resources }) => {
    await createGradingScenario(request, resources);
    await loginAsRole(page, "studentA");
    await page.goto("/student/results");
    await expect(page.getByRole("heading", { name: "My results" })).toBeVisible();
    const violations = await runAxe(page);
    console.log("student results axe:", JSON.stringify(violations));
    expect(serious(violations)).toEqual([]);
  });
});
