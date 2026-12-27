/* eslint-disable @typescript-eslint/no-explicit-any */
import fs from "node:fs";
import path from "node:path";
import { expect, test } from "./fixtures/auth.fixture";
import { ResourceTracker, uniqueTestId } from "./fixtures/cleanup.fixture";
import {
  apiLogin,
  authHeaders,
  autoGrade,
  createDraftExamWithQuestions,
  createEligibleAttemptSetup,
  finalizeAndPublish,
  saveScenarioAnswers,
  submitAttempt,
  type ExamSetup,
} from "./fixtures/exam-workflow";
import type { Page } from "@playwright/test";

const API = "http://127.0.0.1:8000/api/v1";
const OUT_DIR = path.resolve(process.cwd(), "..", "docs", "screenshots", "ex-7");

const VIEWPORTS = [
  { label: "1440", width: 1440, height: 900 },
  { label: "1280", width: 1280, height: 800 },
  { label: "768", width: 768, height: 1024 },
  { label: "390", width: 390, height: 844 },
] as const;

function parseAccounts(): Record<string, string> {
  const accountsPath =
    process.env.E2E_ACCOUNTS_FILE ||
    path.resolve(process.cwd(), "..", "backend", ".env.e2e.accounts");
  const values: Record<string, string> = {};
  for (const rawLine of fs.readFileSync(accountsPath, "utf8").split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith("#") || !line.includes("=")) continue;
    const [key, ...rest] = line.split("=");
    values[key.trim()] = rest.join("=").trim();
  }
  return values;
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

async function capture(page: Page, name: string, width: number, height: number) {
  // The monitored student screen enters fullscreen by design. Exit it before
  // resizing the headless browser window.
  await page.evaluate(async () => {
    if (document.fullscreenElement) {
      try {
        await document.exitFullscreen();
      } catch {
        // ignore
      }
    }
  });
  await page.setViewportSize({ width, height });
  await page.waitForTimeout(150);
  const overflow = await page.evaluate(() => {
    const doc = document.documentElement;
    return {
      scrollWidth: doc.scrollWidth,
      innerWidth: window.innerWidth,
      overflow: doc.scrollWidth - window.innerWidth,
    };
  });
  const file = path.join(OUT_DIR, `${name}-${width}.png`);
  await page.screenshot({ path: file, fullPage: true });
  return { ...overflow, file };
}

test.describe.serial("EX-7 responsive verification", () => {
  let tracker: ResourceTracker;
  let adminToken = "";
  let studentToken = "";
  let studentUserId = "";
  let adminUserId = "";
  let draft: { examId: string; title: string; questions: any[] };
  let attemptSetup: ExamSetup;
  let gradingSetup: ExamSetup;
  let resultSetup: ExamSetup;

  test.beforeAll(async ({ request }) => {
    test.setTimeout(180_000);
    fs.mkdirSync(OUT_DIR, { recursive: true });
    const values = parseAccounts();
    adminToken = await apiLogin(request, values.E2E_ADMIN_EMAIL, values.E2E_ADMIN_PASSWORD);
    const studentEmail = values.E2E_STUDENT_A_EMAIL_ACTUAL || values.E2E_STUDENT_A_EMAIL;
    studentToken = await apiLogin(request, studentEmail, values.E2E_STUDENT_A_PASSWORD);
    adminUserId = values.E2E_ADMIN_USER_ID;
    const me = await request.get(`${API}/auth/me`, { headers: authHeaders(studentToken) });
    studentUserId = (await me.json()).id;

    tracker = new ResourceTracker(uniqueTestId("ex7-responsive"));

    draft = await createDraftExamWithQuestions(
      request,
      adminToken,
      tracker,
      adminUserId,
      "Responsive Draft"
    );

    attemptSetup = await createEligibleAttemptSetup(request, {
      adminToken,
      studentToken,
      studentUserId,
      adminUserId,
      resources: tracker,
      suffix: "Responsive Attempt",
    });

    gradingSetup = await createEligibleAttemptSetup(request, {
      adminToken,
      studentToken,
      studentUserId,
      adminUserId,
      resources: tracker,
      suffix: "Responsive Grading",
    });
    await saveScenarioAnswers(request, studentToken, gradingSetup);
    await submitAttempt(request, studentToken, gradingSetup.sessionId);
    await autoGrade(request, adminToken, gradingSetup.attemptId);

    resultSetup = await createEligibleAttemptSetup(request, {
      adminToken,
      studentToken,
      studentUserId,
      adminUserId,
      resources: tracker,
      suffix: "Responsive Result",
    });
    await saveScenarioAnswers(request, studentToken, resultSetup);
    await submitAttempt(request, studentToken, resultSetup.sessionId);
    await autoGrade(request, adminToken, resultSetup.attemptId);
    const longQuestion = resultSetup.questionByType("long_answer");
    const gradeRes = await request.put(
      `${API}/exam-attempts/${resultSetup.attemptId}/manual-grading/questions/${longQuestion.id}`,
      {
        data: { awarded_marks: 4, feedback: "Responsive check" },
        headers: authHeaders(adminToken),
      }
    );
    expect(gradeRes.ok()).toBeTruthy();
    await finalizeAndPublish(request, adminToken, resultSetup.attemptId);
  });

  test.afterAll(async () => {
    if (tracker) await tracker.cleanup();
  });

  test("administrator exam detail and question editor at each viewport", async ({
    page,
    loginAsRole,
  }) => {
    test.setTimeout(180_000);
    await loginAsRole(page, "admin");
    await page.goto(`/admin/exams/${draft.examId}`);
    await expect(page.getByRole("heading", { name: draft.title })).toBeVisible();
    await expect(page.getByText("Which color is the sky?").first()).toBeVisible();
    for (const vp of VIEWPORTS) {
      const detail = await capture(page, "admin-exam-detail", vp.width, vp.height);
      expect(detail.overflow, JSON.stringify(detail)).toBeLessThanOrEqual(1);
      await page.getByRole("button", { name: "Add question" }).click();
      await expect(page.getByRole("dialog")).toBeVisible();
      const editor = await capture(page, "admin-question-editor", vp.width, vp.height);
      expect(editor.overflow, JSON.stringify(editor)).toBeLessThanOrEqual(1);
      await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();
      await expect(page.getByRole("dialog")).toHaveCount(0);
    }
  });

  test("student session detail and attempt at each viewport", async ({
    page,
    loginAsRole,
  }) => {
    test.setTimeout(180_000);
    await page.context().grantPermissions(["camera", "microphone"]);
    // The student screen requests browser fullscreen while monitoring. Stub
    // it here so the headless window can be resized for layout checks.
    await page.addInitScript(() => {
      Element.prototype.requestFullscreen = () => Promise.resolve();
    });
    await loginAsRole(page, "studentA");
    for (const vp of VIEWPORTS) {
      await page.goto(`/student/exams/${attemptSetup.sessionId}`);
      await expect(page.getByText(attemptSetup.title).first()).toBeVisible();
      const detail = await capture(page, "student-session-detail", vp.width, vp.height);
      expect(detail.overflow, JSON.stringify(detail)).toBeLessThanOrEqual(1);

      await page.goto(`/student/exams/${attemptSetup.sessionId}/attempt`);
      await expect(page.getByText("Which color is the sky?").first()).toBeVisible();
      const attempt = await capture(page, "student-attempt", vp.width, vp.height);
      expect(attempt.overflow, JSON.stringify(attempt)).toBeLessThanOrEqual(1);
    }
  });

  test("manual grading and result finalization at each viewport", async ({
    page,
    loginAsRole,
  }) => {
    test.setTimeout(180_000);
    await loginAsRole(page, "admin");
    for (const vp of VIEWPORTS) {
      await page.goto(`/admin/grading/${gradingSetup.attemptId}`);
      await expect(page.getByRole("heading", { name: "Manual grading" })).toBeVisible();
      const questionButton = page.getByRole("button", {
        name: "Explain why the sky is blue.",
      });
      if (await questionButton.count()) {
        await questionButton.first().click();
      }
      const grading = await capture(page, "manual-grading", vp.width, vp.height);
      expect(grading.overflow, JSON.stringify(grading)).toBeLessThanOrEqual(1);

      await page.goto("/admin/results");
      await expect(page.getByRole("heading", { name: "Result finalization" })).toBeVisible();
      const rowName = new RegExp(escapeRegExp(gradingSetup.title));
      const row = page.getByRole("button", { name: rowName }).first();
      await expect(row).toBeVisible();
      await row.click();
      await expect(page.getByText("Loading result…")).toHaveCount(0, {
        timeout: 10_000,
      });
      const results = await capture(page, "result-finalization", vp.width, vp.height);
      expect(results.overflow, JSON.stringify(results)).toBeLessThanOrEqual(1);
    }
  });

  test("student results at each viewport", async ({ page, loginAsRole }) => {
    test.setTimeout(180_000);
    await loginAsRole(page, "studentA");
    for (const vp of VIEWPORTS) {
      await page.goto("/student/results");
      const rowName = new RegExp(escapeRegExp(resultSetup.title));
      const row = page.getByRole("button", { name: rowName }).first();
      await expect(row).toBeVisible();
      await row.click();
      const results = await capture(page, "student-results", vp.width, vp.height);
      expect(results.overflow, JSON.stringify(results)).toBeLessThanOrEqual(1);
    }
  });
});
