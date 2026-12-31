/* eslint-disable @typescript-eslint/no-explicit-any */
import { expect, test } from "./fixtures/auth.fixture";
import { loadManifest } from "./fixtures/data.fixture";
import { ResourceTracker, uniqueTestId } from "./fixtures/cleanup.fixture";
import type { Page } from "@playwright/test";

const manifest = loadManifest();

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function toLocalDateTimeInput(date: Date): string {
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

async function apiRequest(page: Page, method: string, path: string, token: string, body?: unknown) {
  return page.request.fetch(`http://127.0.0.1:8000/api/v1${path}`, {
    method,
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    data: body,
  });
}

type ApiResult = { status: number; body: any };

async function api(
  page: Page,
  method: string,
  path: string,
  token: string,
  body?: unknown
): Promise<ApiResult> {
  const response = await apiRequest(page, method, path, token, body);
  return { status: response.status(), body: await response.json().catch(() => null) };
}

async function navTo(page: Page, label: string): Promise<void> {
  await page.getByRole("navigation", { name: "Primary navigation" }).getByRole("link", { name: label }).click();
}

async function createExam(page: Page, title: string): Promise<string> {
  await navTo(page, "Exams");
  await page.getByRole("button", { name: "Create exam" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  const now = Date.now();
  await page.locator("#exam-title").fill(title);
  await page.locator("#exam-description").fill("EX-7 browser acceptance");
  await page.locator("#exam-start").fill(toLocalDateTimeInput(new Date(now - 5 * 60 * 1000)));
  await page.locator("#exam-end").fill(toLocalDateTimeInput(new Date(now + 2 * 60 * 60 * 1000)));
  await page.locator("#exam-duration").fill("30");
  const responsePromise = page.waitForResponse((r) => r.url().includes("/api/v1/exams") && r.request().method() === "POST");
  await page.getByRole("button", { name: "Create exam" }).click();
  const response = await responsePromise;
  expect(response.ok()).toBeTruthy();
  const body = await response.json();
  return body.id as string;
}

async function findExamRow(page: Page, title: string): Promise<void> {
  for (let i = 0; i < 50; i++) {
    const row = page.locator("tr", { hasText: title }).first();
    if (await row.count()) {
      await row.getByRole("link", { name: "View" }).click();
      await expect(page.getByRole("heading", { name: title })).toBeVisible();
      return;
    }
    const next = page.getByRole("button", { name: "Next page" });
    if ((await next.count()) === 0 || (await next.isDisabled())) break;
    await Promise.all([
      page.waitForResponse((r) => r.request().method() === "GET" && r.url().includes("/api/v1/exams")),
      next.click(),
    ]);
    await page.waitForTimeout(100);
  }
  await expect(page.locator("tr", { hasText: title }).first()).toBeVisible();
  await page.locator("tr", { hasText: title }).first().getByRole("link", { name: "View" }).click();
  await expect(page.getByRole("heading", { name: title })).toBeVisible();
}

async function openQuestionDialog(page: Page, prompt: string): Promise<any> {
  const row = page.locator("li").filter({ hasText: prompt }).first();
  await row.getByRole("button", { name: "Edit question" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  return dialog;
}

async function openAddQuestion(page: Page, typeLabel: string, prompt: string, marks: number): Promise<void> {
  await page.getByRole("button", { name: "Add question" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await dialog.locator("#question-type").click();
  await page.getByRole("option", { name: typeLabel, exact: true }).click();
  await dialog.locator("#question-prompt").fill(prompt);
  await dialog.locator("#question-marks").fill(String(marks));
  const responsePromise = page.waitForResponse((r) => r.url().includes("/api/v1/exams/") && r.url().includes("/questions") && r.request().method() === "POST");
  await dialog.getByRole("button", { name: "Create question" }).click();
  const response = await responsePromise;
  expect(response.ok()).toBeTruthy();
  await expect(page.getByText("Question created.").first()).toBeVisible();
  await expect(dialog).toHaveCount(0);
}

async function addOption(dialog: any, text: string): Promise<void> {
  await dialog.getByLabel("New option text").fill(text);
  const responsePromise = (dialog.page() as Page).waitForResponse((r) => r.url().includes("/options") && r.request().method() === "POST");
  await dialog.getByRole("button", { name: "Add", exact: true }).click();
  const response = await responsePromise;
  expect(response.ok()).toBeTruthy();
  await expect((dialog as any).page().getByText("Option added.").first()).toBeVisible();
}

test.describe.serial("EX-7 examination browser acceptance", () => {
  let adminToken = "";
  let studentAToken = "";
  let studentBToken = "";
  let examId = "";
  let examTitle = "";
  let sessionId = "";
  let attemptId = "";
  let studentAId = "";
  let studentBId = "";
  let participantAId = "";
  let tracker: ResourceTracker;

  test.beforeAll(async ({ request }) => {
    tracker = new ResourceTracker(uniqueTestId("ex7-workflow"));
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
    const adminEmail = values.E2E_ADMIN_EMAIL;
    const adminPassword = values.E2E_ADMIN_PASSWORD;
    const studentAEmail = values.E2E_STUDENT_A_EMAIL_ACTUAL || values.E2E_STUDENT_A_EMAIL;
    const studentAPassword = values.E2E_STUDENT_A_PASSWORD;
    const studentBEmail = values.E2E_STUDENT_B_EMAIL_ACTUAL || values.E2E_STUDENT_B_EMAIL;
    const studentBPassword = values.E2E_STUDENT_B_PASSWORD;

    const adminLogin = await request.post("/api/v1/auth/login", { data: { email: adminEmail, password: adminPassword } });
    expect(adminLogin.ok()).toBeTruthy();
    adminToken = (await adminLogin.json()).access_token;

    const studentALogin = await request.post("/api/v1/auth/login", { data: { email: studentAEmail, password: studentAPassword } });
    expect(studentALogin.ok()).toBeTruthy();
    studentAToken = (await studentALogin.json()).access_token;

    const studentBLogin = await request.post("/api/v1/auth/login", { data: { email: studentBEmail, password: studentBPassword } });
    expect(studentBLogin.ok()).toBeTruthy();
    studentBToken = (await studentBLogin.json()).access_token;

    const studentAMe = await request.get("/api/v1/auth/me", { headers: { Authorization: `Bearer ${studentAToken}` } });
    studentAId = (await studentAMe.json()).id;
    const studentBMe = await request.get("/api/v1/auth/me", { headers: { Authorization: `Bearer ${studentBToken}` } });
    studentBId = (await studentBMe.json()).id;
  });

  test.afterAll(async () => {
    if (tracker) await tracker.cleanup();
  });

  test("administrator creates and edits a draft exam", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "admin");
    const title = `EX7 Admin Acceptance ${Date.now()}`;
    examTitle = `${title} Updated`;
    examId = await createExam(page, title);
    tracker.track({ type: "exam", id: examId, created_by: manifest.adminUserId });
    await findExamRow(page, title);
    await page.getByRole("button", { name: "Edit" }).click();
    const editDialog = page.getByRole("dialog");
    await expect(editDialog).toBeVisible();
    await editDialog.locator("#exam-title").fill(`${title} Updated`);
    const patchResponse = page.waitForResponse((r) => r.url().includes(`/api/v1/exams/${examId}`) && r.request().method() === "PATCH");
    await editDialog.getByRole("button", { name: "Save changes" }).click();
    expect((await patchResponse).ok()).toBeTruthy();
    await expect(page.getByRole("heading", { name: `${title} Updated` })).toBeVisible();
  });

  test("administrator adds five question types and configures answers", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "admin");
    await page.goto(`/admin/exams/${examId}`);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();

    // Validation checks.
    await page.getByRole("button", { name: "Add question" }).click({ force: true });
    const dialog = page.getByRole("dialog");
    await dialog.locator("#question-type").click();
    await page.getByRole("option", { name: "Multiple choice", exact: true }).click();
    await dialog.getByRole("button", { name: "Create question" }).click();
    await expect(page.getByText("Question prompt is required.").first()).toBeVisible();
    await dialog.locator("#question-prompt").fill("Validation question");
    await dialog.locator("#question-marks").fill("0");
    await dialog.getByRole("button", { name: "Create question" }).click();
    await expect(page.getByText("Marks must be greater than 0.").first()).toBeVisible();
    await dialog.getByRole("button", { name: "Cancel" }).click();

    // Create the five supported question types.
    const prompts = {
      mc: "EX7 multiple choice question",
      ms: "EX7 multiple select question",
      tf: "EX7 true false question",
      short: "EX7 short answer question",
      long: "EX7 long answer question",
    };
    await openAddQuestion(page, "Multiple choice", prompts.mc, 2);
    await openAddQuestion(page, "Multiple select", prompts.ms, 3);
    await openAddQuestion(page, "True / False", prompts.tf, 1);
    await openAddQuestion(page, "Short answer", prompts.short, 2);
    await openAddQuestion(page, "Long answer", prompts.long, 5);

    // Multiple choice: add/edit/reorder/delete options and set correct answer.
    const mcDialog = await openQuestionDialog(page, prompts.mc);
    await addOption(mcDialog, "Blue");
    await addOption(mcDialog, "Green");
    await addOption(mcDialog, "Red");
    await expect(mcDialog.getByText("3 options")).toBeVisible();

    // Empty option validation.
    await mcDialog.getByRole("button", { name: "Add", exact: true }).click();
    await expect(page.getByText("Option text is required.").first()).toBeVisible();

    // Edit option.
    const greenRow = mcDialog.locator("li").filter({ hasText: "Green" }).first();
    await greenRow.getByRole("button", { name: "Edit option" }).click();
    await mcDialog.getByLabel("Edit option text").fill("Emerald");
    await mcDialog.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText("Option updated.").first()).toBeVisible();
    await expect(mcDialog.getByText("Emerald").first()).toBeVisible();

    // Reorder and delete.
    const emeraldRow = mcDialog.locator("li").filter({ hasText: "Emerald" }).first();
    await emeraldRow.getByRole("button", { name: "Move option up" }).click();
    await page.waitForTimeout(200);
    await emeraldRow.getByRole("button", { name: "Delete option" }).click();
    await expect(page.getByText("Option deleted.").first()).toBeVisible();
    await addOption(mcDialog, "Red");

    // Configure correct answer.
    await mcDialog.getByRole("radio", { name: /Blue/ }).check();
    await mcDialog.getByRole("button", { name: "Save correct answer" }).click();
    await expect(page.getByText("Correct answer saved.").first()).toBeVisible();
    await mcDialog.getByRole("button", { name: "Cancel" }).click();

    // Multiple select: add options and correct answer.
    const msDialog = await openQuestionDialog(page, prompts.ms);
    await addOption(msDialog, "A");
    await addOption(msDialog, "B");
    await addOption(msDialog, "C");
    await msDialog.getByRole("checkbox", { name: /A/ }).check();
    await msDialog.getByRole("checkbox", { name: /B/ }).check();
    await msDialog.getByRole("button", { name: "Save correct answer" }).click();
    await expect(page.getByText("Correct answer saved.").first()).toBeVisible();
    await msDialog.getByRole("button", { name: "Cancel" }).click();

    // True / false.
    const tfDialog = await openQuestionDialog(page, prompts.tf);
    await addOption(tfDialog, "True");
    await addOption(tfDialog, "False");
    await tfDialog.getByRole("radio", { name: /True/ }).check();
    await tfDialog.getByRole("button", { name: "Save correct answer" }).click();
    await expect(page.getByText("Correct answer saved.").first()).toBeVisible();
    await tfDialog.getByRole("button", { name: "Cancel" }).click();

    // Short answer.
    const shortDialog = await openQuestionDialog(page, prompts.short);
    await shortDialog.getByLabel("Accepted answer").fill("  Hello World  ");
    await shortDialog.getByRole("button", { name: "Save correct answer" }).click();
    await expect(page.getByText("Correct answer saved.").first()).toBeVisible();
    await shortDialog.getByRole("button", { name: "Cancel" }).click();

    // Long answer requires manual grading.
    const longDialog = await openQuestionDialog(page, prompts.long);
    await longDialog.getByRole("button", { name: "Save correct answer" }).click();
    await expect(page.getByText("Correct answer saved.").first()).toBeVisible();
    await longDialog.getByRole("button", { name: "Cancel" }).click();
  });

  test("administrator publishes exam and creates a session", async ({ page, loginAsRole, credentials }) => {
    test.slow();
    await loginAsRole(page, "admin");
    await page.goto(`/admin/exams/${examId}`);
    await page.getByRole("button", { name: "Publish" }).click();
    const publishDialog = page.getByRole("dialog");
    await expect(publishDialog).toBeVisible();
    const publishResponse = page.waitForResponse((r) => r.url().includes(`/api/v1/exams/${examId}`) && r.request().method() === "PATCH");
    await publishDialog.getByRole("button", { name: "Publish" }).click();
    expect((await publishResponse).ok()).toBeTruthy();
    await expect(page.getByText("Exam published.").first()).toBeVisible();
    await expect(page.getByRole("button", { name: "Add question" })).toHaveCount(0);

    // Published exam cannot be edited through the API.
    const patch = await api(page, "PATCH", `/exams/${examId}`, adminToken, { title: "Changed" });
    expect(patch.status).toBe(409);
    const questionCreate = await api(page, "POST", `/exams/${examId}/questions`, adminToken, {
      question_type: "short_answer",
      prompt: "Should fail",
      marks: 1,
      position: 99,
      is_required: true,
    });
    expect(questionCreate.status).toBe(409);

    // Existing questions and options cannot be changed on a published exam.
    const existingQuestions = await api(page, "GET", `/exams/${examId}/questions`, adminToken);
    expect(existingQuestions.status).toBe(200);
    const firstQuestion = existingQuestions.body[0];
    const firstOption = firstQuestion.options[0];
    expect((await api(page, "PATCH", `/exams/${examId}/questions/${firstQuestion.id}`, adminToken, { prompt: "Changed" })).status).toBe(409);
    expect((await api(page, "DELETE", `/exams/${examId}/questions/${firstQuestion.id}`, adminToken)).status).toBe(409);
    expect((await api(page, "PATCH", `/exams/${examId}/questions/${firstQuestion.id}/correct-answer`, adminToken, { correct_option_ids: [firstOption.id] })).status).toBe(409);
    expect((await api(page, "POST", `/exams/${examId}/questions/${firstQuestion.id}/options`, adminToken, { option_text: "New", position: 9 })).status).toBe(409);
    expect((await api(page, "POST", `/exams/${examId}/questions/reorder`, adminToken, { question_ids: [firstQuestion.id] })).status).toBe(409);

    // Create the session through the browser form.
    await navTo(page, "Exam sessions");
    await page.getByRole("button", { name: "Create session" }).click();
    const createDialog = page.getByRole("dialog");
    await expect(createDialog).toBeVisible();
    await createDialog.locator("#session-exam").click();
    // The published-exam list is long; use the select typeahead to jump to
    // the exact exam title without relying on scrolling a Radix viewport.
    await page.keyboard.type(examTitle, { delay: 5 });
    await page.keyboard.press("Enter");
    await expect(createDialog.locator("#session-exam")).toContainText(examTitle);
    const now = Date.now();
    await createDialog.locator("#session-start").fill(toLocalDateTimeInput(new Date(now - 5 * 60 * 1000)));
    await createDialog.locator("#session-end").fill(toLocalDateTimeInput(new Date(now + 30 * 60 * 1000)));
    const createSessionResponse = page.waitForResponse((r) => r.url().includes("/api/v1/exam-sessions") && r.request().method() === "POST");
    await createDialog.getByRole("button", { name: "Create session" }).click();
    const createdSessionRes = await createSessionResponse;
    expect(createdSessionRes.ok()).toBeTruthy();
    sessionId = (await createdSessionRes.json()).id;
    expect(sessionId).toBeTruthy();
    tracker.track({ type: "exam_session", id: sessionId, exam_id: examId });
    await expect(page.getByText("Exam session created.").first()).toBeVisible();

    // Open the session detail and assign participants through the browser dialogs.
    await page.goto(`/admin/exam-sessions/${sessionId}`);
    await expect(page.getByRole("heading", { name: examTitle })).toBeVisible();
    for (const [label, cred, studentId] of [
      ["A", credentials.studentA, studentAId],
      ["B", credentials.studentB, studentBId],
    ] as const) {
      await page.getByRole("button", { name: "Add participant" }).click();
      const addDialog = page.getByRole("dialog");
      await expect(addDialog).toBeVisible();
      await addDialog.locator("#participant-student-search").fill(cred.email);
      await addDialog.locator("#participant-student").click();
      await page.getByRole("option", { name: new RegExp(escapeRegExp(cred.email)) }).click();
      const assignResponse = page.waitForResponse((r) => r.url().includes(`/api/v1/exam-sessions/${sessionId}/participants`) && r.request().method() === "POST");
      await addDialog.getByRole("button", { name: "Add participant" }).click();
      const assigned = await assignResponse;
      expect(assigned.ok()).toBeTruthy();
      const body = await assigned.json();
      if (label === "A") participantAId = body.id;
      tracker.track({
        type: "participant",
        id: body.id,
        exam_session_id: sessionId,
        student_id: studentId,
      });
      await expect(page.getByText("Participant added.").first()).toBeVisible();
    }

    // Assign a supervisor through the browser.
    await page.getByRole("combobox", { name: "Select supervisor" }).click();
    await page.getByRole("option", { name: "E2E Supervisor A", exact: true }).click();
    const assignSupervisorResponse = page.waitForResponse((r) => r.url().includes(`/api/v1/exam-sessions/${sessionId}/supervisors`) && r.request().method() === "POST");
    await page.getByRole("button", { name: "Assign", exact: true }).click();
    expect((await assignSupervisorResponse).ok()).toBeTruthy();
    await expect(page.getByText("Supervisor assigned.").first()).toBeVisible();
    await expect(page.getByText("E2E Supervisor A").first()).toBeVisible();

    // Start the session from the browser.
    await page.getByRole("button", { name: "Start", exact: true }).click();
    const startDialog = page.getByRole("dialog");
    await expect(startDialog).toBeVisible();
    const startResponse = page.waitForResponse((r) => r.url().includes(`/api/v1/exam-sessions/${sessionId}/start`) && r.request().method() === "POST");
    await startDialog.getByRole("button", { name: "Start session" }).click();
    expect((await startResponse).ok()).toBeTruthy();
    await expect(page.getByText("Session started.").first()).toBeVisible();
  });

  test("administrator archive restrictions are enforced in the UI and API", async ({ page, loginAsRole }) => {
    const createRes = await page.request.post("http://127.0.0.1:8000/api/v1/exams", {
      data: { title: `EX7 Archive Exam ${Date.now()}`, description: "archive check", duration_minutes: 30, status: "draft" },
      headers: { Authorization: `Bearer ${adminToken}` },
    });
    expect(createRes.ok()).toBeTruthy();
    const archiveExam = await createRes.json();
    tracker.track({ type: "exam", id: archiveExam.id, created_by: manifest.adminUserId });

    await loginAsRole(page, "admin");
    await page.goto(`/admin/exams/${archiveExam.id}`);
    await page.getByRole("button", { name: "Publish" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Publish" }).click();
    await expect(page.getByText("Exam published.").first()).toBeVisible();
    await page.getByRole("button", { name: "Archive" }).click();
    const archiveDialog = page.getByRole("dialog");
    await expect(archiveDialog).toBeVisible();
    await archiveDialog.getByRole("button", { name: "Archive" }).click();
    await expect(page.getByText("Exam archived.").first()).toBeVisible();

    // Archived exams are read-only in the UI.
    await expect(page.getByRole("button", { name: "Edit" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Add question" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Publish" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Archive" })).toHaveCount(0);

    // Archived exams reject edits, status changes, questions, and new sessions.
    expect((await api(page, "PATCH", `/exams/${archiveExam.id}`, adminToken, { title: "Changed" })).status).not.toBe(200);
    expect((await api(page, "PATCH", `/exams/${archiveExam.id}`, adminToken, { status: "published" })).status).not.toBe(200);
    expect((await api(page, "POST", `/exams/${archiveExam.id}/questions`, adminToken, {
      question_type: "short_answer", prompt: "Should fail", marks: 1, position: 1, is_required: true,
    })).status).not.toBe(201);
    expect((await api(page, "POST", "/exam-sessions", adminToken, {
      exam_id: archiveExam.id,
      scheduled_start: new Date(Date.now() - 60 * 1000).toISOString(),
      scheduled_end: new Date(Date.now() + 3600 * 1000).toISOString(),
    })).status).not.toBe(201);

    // Non-administrators cannot edit exams.
    expect((await api(page, "PATCH", `/exams/${archiveExam.id}`, studentAToken, { title: "Changed" })).status).toBe(403);
  });

  test("student completes attempt workflow", async ({ page, loginAsRole }) => {
    await page.context().grantPermissions(["camera", "microphone"]);
    await loginAsRole(page, "studentA");
    await page.goto(`/student/exams/${sessionId}`);
    const ack = page.getByRole("checkbox", { name: /acknowledge/i });
    if (!(await ack.isChecked())) {
      await expect(ack).toBeEnabled();
      await ack.click();
    }
    await page.getByRole("button", { name: "Join exam session" }).click();
    await expect(page.getByText("Joined exam session.").first()).toBeVisible();
    await page.getByRole("button", { name: /Start monitoring/i }).click();
    await expect(page.getByText("Monitoring session ready.").first()).toBeVisible();
    const contextRes = await page.request.get(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${sessionId}/student-context`,
      { headers: { Authorization: `Bearer ${studentAToken}` } }
    );
    expect(contextRes.ok()).toBeTruthy();
    const context = await contextRes.json();
    const monitoringSessionId = context.monitoring?.id as string;
    expect(monitoringSessionId).toBeTruthy();
    tracker.track({
      type: "monitoring_session_artifacts",
      monitoring_session_id: monitoringSessionId,
      participant_id: participantAId,
    });
    tracker.track({
      type: "monitoring_session",
      id: monitoringSessionId,
      participant_id: participantAId,
    });
    const attemptLink = page.getByRole("link", { name: "Start exam" });
    await expect(attemptLink).toBeVisible();
    await attemptLink.click();
    await page.getByRole("button", { name: "Start exam" }).click();
    await expect(page.getByText("EX7 multiple choice question")).toBeVisible();

    await page.getByRole("radio", { name: /Blue/ }).click();
    await expect(page.getByText("Saved").first()).toBeVisible();
    await page.getByRole("checkbox", { name: /A/ }).check();
    await page.getByRole("checkbox", { name: /B/ }).check();
    await page.getByRole("radio", { name: /True/ }).check();
    await page.getByRole("textbox", { name: /Answer for question 4/i }).fill("  hello world  ");

    // Force one recoverable save failure, then retry.
    await page.route("**/attempt/answers/*", (route) => route.abort(), { times: 1 });
    await page.getByRole("textbox", { name: /Answer for question 5/i }).fill("student long answer");
    await expect(page.getByText(/Save failed/).first()).toBeVisible({ timeout: 10_000 });
    await page.unroute("**/attempt/answers/*");
    await page.getByRole("button", { name: /Retry saving/i }).first().click();
    await expect(page.getByText("Saved").first()).toBeVisible({ timeout: 10_000 });

    await page.reload();
    await expect(page.getByRole("radio", { name: /Blue/ })).toBeChecked();
    await expect(page.getByRole("checkbox", { name: /A/ })).toBeChecked();
    await expect(page.getByRole("checkbox", { name: /B/ })).toBeChecked();
    await expect(page.getByRole("radio", { name: /True/ })).toBeChecked();
    await expect(page.getByRole("textbox", { name: /Answer for question 4/i })).toHaveValue("  hello world  ");

    await page.getByRole("button", { name: "Submit exam" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Submit", exact: true }).click();
    await expect(page.getByText(/finalized \(submitted\)/)).toBeVisible();
    await expect(page.getByText("Status: submitted")).toBeVisible();
    await expect(page.getByText("Answered 5 of 5 questions.")).toBeVisible();

    await page.reload();
    await expect(page.getByText(/finalized \(submitted\)/)).toBeVisible();
    await expect(page.getByRole("radio", { name: /Blue/ })).toBeDisabled();
    await expect(page.getByRole("button", { name: "Submit exam" })).toHaveCount(0);
  });

  test("admin grades, finalizes, publishes, and student sees result", async ({ page, request, loginAsRole }) => {
    const studentToken = studentAToken;
    const attemptRes = await request.get(`http://127.0.0.1:8000/api/v1/exam-sessions/${sessionId}/attempt`, {
      headers: { Authorization: `Bearer ${studentToken}` },
    });
    expect(attemptRes.ok()).toBeTruthy();
    const attempt = await attemptRes.json();
    attemptId = attempt.id;

    const autoRes = await request.post(`http://127.0.0.1:8000/api/v1/exam-attempts/${attemptId}/grade`, {
      headers: { Authorization: `Bearer ${adminToken}` },
    });
    expect(autoRes.ok()).toBeTruthy();
    const grading = await autoRes.json();
    expect(grading.status).toBe("partially_graded");
    expect(grading.total_awarded_marks).toBe(8);
    expect(grading.total_max_marks).toBe(13);

    // Unpublished result is hidden from the student.
    await loginAsRole(page, "studentA");
    await page.goto("/student/results");
    await expect(page.getByRole("button", { name: new RegExp(escapeRegExp(examTitle)) })).toHaveCount(0);
    const hiddenRes = await request.get(`http://127.0.0.1:8000/api/v1/me/results/${attemptId}`, {
      headers: { Authorization: `Bearer ${studentToken}` },
    });
    expect(hiddenRes.status()).toBe(404);
    const ownListBefore = await request.get("http://127.0.0.1:8000/api/v1/me/results", {
      headers: { Authorization: `Bearer ${studentToken}` },
    });
    expect(ownListBefore.ok()).toBeTruthy();
    expect((await ownListBefore.json()).some((item: any) => item.attempt_id === attemptId)).toBe(false);

    // Incomplete grading cannot be finalized.
    const incompleteFinalize = await request.post(`http://127.0.0.1:8000/api/v1/exam-attempts/${attemptId}/finalize`, {
      headers: { Authorization: `Bearer ${adminToken}` },
    });
    expect(incompleteFinalize.status()).toBe(409);

    // Only administrators can finalize or publish results.
    const studentFinalize = await request.post(`http://127.0.0.1:8000/api/v1/exam-attempts/${attemptId}/finalize`, {
      headers: { Authorization: `Bearer ${studentToken}` },
    });
    expect(studentFinalize.status()).toBe(403);
    const studentPublish = await request.post(`http://127.0.0.1:8000/api/v1/exam-attempts/${attemptId}/publish`, {
      headers: { Authorization: `Bearer ${studentToken}` },
    });
    expect(studentPublish.status()).toBe(403);

    // Manual grading.
    await loginAsRole(page, "admin");
    await page.goto(`/admin/grading/${attemptId}`);
    await expect(page.getByRole("heading", { name: "Manual grading" })).toBeVisible();
    await page.getByRole("button", { name: "EX7 long answer question" }).click();
    await page.locator("#marks").fill("6");
    await page.getByRole("button", { name: "Save grade" }).click();
    await expect(page.getByText(/Marks must be between 0 and 5/).first()).toBeVisible();
    await expect(page.locator("#marks")).toHaveAttribute("aria-invalid", "true");

    await page.locator("#marks").fill("4");
    await page.locator("#feedback").fill("Good explanation.");
    await page.getByRole("button", { name: "Save grade" }).click();
    await expect(page.getByText("Grade saved.").first()).toBeVisible();
    await expect(page.getByText(/Total: 12 \/ 13/)).toBeVisible();

    // Grade correction.
    await page.getByRole("button", { name: "Completed" }).click();
    await page.getByRole("button", { name: "EX7 long answer question" }).click();
    await page.locator("#marks").fill("5");
    await page.getByRole("button", { name: "Save grade" }).click();
    const overwriteDialog = page.getByRole("dialog");
    await expect(overwriteDialog).toBeVisible();
    await overwriteDialog.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText("Grade saved.").first()).toBeVisible();
    await expect(page.getByText(/Total: 13 \/ 13/)).toBeVisible();

    // Re-running automatic grading preserves the manual grade.
    const rerunRes = await request.post(`http://127.0.0.1:8000/api/v1/exam-attempts/${attemptId}/grade`, {
      headers: { Authorization: `Bearer ${adminToken}` },
    });
    expect(rerunRes.ok()).toBeTruthy();
    const rerun = await rerunRes.json();
    expect(rerun.total_awarded_marks).toBe(13);
    expect(rerun.status).toBe("graded");

    // Finalize and publish.
    const resultRowName = new RegExp(escapeRegExp(examTitle));
    await page.goto("/admin/results");
    await page.getByRole("button", { name: resultRowName }).first().click();
    await page.getByRole("button", { name: "Finalize" }).click();
    await expect(page.getByText("Result finalized.").first()).toBeVisible();
    await expect(page.getByText(/13 \/ 13/)).toBeVisible();
    await page.getByRole("button", { name: "Publish" }).click();
    const publishDialog = page.getByRole("dialog");
    await expect(publishDialog).toBeVisible();
    await publishDialog.getByRole("button", { name: "Publish" }).click();
    await expect(page.getByText("Result published.").first()).toBeVisible();
    await expect(page.getByRole("button", { name: "Publish" })).toBeDisabled();

    // Student sees only their own published result.
    await loginAsRole(page, "studentA");
    await page.goto("/student/results");
    const ownListAfter = await request.get("http://127.0.0.1:8000/api/v1/me/results", {
      headers: { Authorization: `Bearer ${studentToken}` },
    });
    expect(ownListAfter.ok()).toBeTruthy();
    expect((await ownListAfter.json()).some((item: any) => item.attempt_id === attemptId)).toBe(true);
    await page.getByRole("button", { name: resultRowName }).first().click();
    await expect(page.getByText(/13 \/ 13/)).toBeVisible();
    const otherResultRes = await request.get(`http://127.0.0.1:8000/api/v1/me/results/${attemptId}`, {
      headers: { Authorization: `Bearer ${studentBToken}` },
    });
    expect(otherResultRes.status()).toBe(404);
    await loginAsRole(page, "studentB");
    await page.goto("/student/results");
    await expect(page.getByRole("button", { name: resultRowName })).toHaveCount(0);

    // Correction requires re-finalization and republication.
    await loginAsRole(page, "admin");
    await page.goto(`/admin/grading/${attemptId}`);
    await page.getByRole("button", { name: "Completed" }).click();
    await page.getByRole("button", { name: "EX7 long answer question" }).click();
    await page.locator("#marks").fill("3");
    await page.getByRole("button", { name: "Save grade" }).click();
    const correctionDialog = page.getByRole("dialog");
    await expect(correctionDialog).toBeVisible();
    await correctionDialog.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText("Grade saved.").first()).toBeVisible();

    // Student still sees the previously published 13 until re-finalization.
    await loginAsRole(page, "studentA");
    await page.goto("/student/results");
    await page.getByRole("button", { name: resultRowName }).first().click();
    await expect(page.getByText(/13 \/ 13/)).toBeVisible();

    // Re-finalize and republish, then the corrected 11 becomes visible.
    await loginAsRole(page, "admin");
    await page.goto("/admin/results");
    await page.getByRole("button", { name: resultRowName }).first().click();
    await page.getByRole("button", { name: "Finalize" }).click();
    await expect(page.getByText("Result finalized.").first()).toBeVisible();
    await page.getByRole("button", { name: "Publish" }).click();
    const republishDialog = page.getByRole("dialog");
    await expect(republishDialog).toBeVisible();
    await republishDialog.getByRole("button", { name: "Publish" }).click();
    await expect(page.getByText("Result published.").first()).toBeVisible();

    await loginAsRole(page, "studentA");
    await page.goto("/student/results");
    await page.getByRole("button", { name: resultRowName }).first().click();
    await expect(page.getByText(/11 \/ 13/)).toBeVisible();
    await expect(
      page.getByRole("heading", { name: "Answer review" })
    ).toBeVisible();
    await expect(page.getByText(/EX7 multiple choice question/)).toBeVisible();
    await expect(page.getByText(/Your answer:/).first()).toBeVisible();
    await expect(page.getByText(/Good explanation\./).first()).toBeVisible();
  });
});

