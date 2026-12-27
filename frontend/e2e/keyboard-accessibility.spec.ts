/* eslint-disable @typescript-eslint/no-explicit-any */
import fs from "node:fs";
import path from "node:path";
import type { Page } from "@playwright/test";
import { expect, test } from "./fixtures/auth.fixture";
import { loadManifest } from "./fixtures/data.fixture";
import {
  API,
  apiLogin,
  authHeaders,
  autoGrade,
  createDraftExamWithQuestions,
  createEligibleAttemptSetup,
  fetchJson,
  saveAnswer,
  submitAttempt,
} from "./fixtures/exam-workflow";

const manifest = loadManifest();

type ActiveInfo = {
  tag: string;
  label: string;
  id: string;
  inDialog: boolean;
  focusVisible: boolean;
  focusVisibleMatch: boolean;
  matchesFocus?: boolean;
  matchesFocusWithin?: boolean;
  sameNode?: boolean;
  boxShadow: string;
  outline: string;
};

async function readActive(page: Page): Promise<ActiveInfo> {
  return page.evaluate(async () => {
    const el = document.activeElement as HTMLElement | null;
    if (!el || el === document.body) {
      return {
        tag: "body",
        label: "",
        id: "",
        inDialog: false,
        focusVisible: false,
        focusVisibleMatch: false,
        boxShadow: "none",
        outline: "none",
      };
    }
    // Wait for the 150ms focus-ring box-shadow transition to settle.
    await Promise.all(
      el.getAnimations().map((animation) => animation.finished.catch(() => undefined))
    );
    const isField =
      el instanceof HTMLInputElement ||
      el instanceof HTMLTextAreaElement ||
      el instanceof HTMLSelectElement;
    const label = (
      el.getAttribute("aria-label") ||
      (isField
        ? (el.labels && el.labels[0]?.textContent) ||
          el.getAttribute("placeholder") ||
          ""
        : el.textContent) ||
      ""
    )
      .trim()
      .replace(/\s+/g, " ")
      .slice(0, 120);
    const style = getComputedStyle(el);
    // Chromium focuses an inner shadow field in date/time inputs, so the
    // host matches :focus-within instead of :focus-visible.
    const isDateTimeInput =
      el instanceof HTMLInputElement && el.type === "datetime-local";
    const focusVisibleMatch =
      el.matches(":focus-visible") ||
      (isDateTimeInput && el.matches(":focus-within"));
    const ringVisible = style.boxShadow
      .split(/,(?![^(]*\))/)
      .some((shadow) => {
        if (!/0px 0px 0px [1-9]/.test(shadow)) return false;
        const colorMatch = shadow.match(/rgba?\(([^)]+)\)/);
        if (!colorMatch) return false;
        const parts = colorMatch[1].split(",").map(Number);
        const alpha = parts.length === 4 ? parts[3] : 1;
        return alpha > 0.05;
      });
    const outlineVisible =
      style.outlineStyle !== "none" && parseFloat(style.outlineWidth) > 0;
    const focusVisible = focusVisibleMatch && (ringVisible || outlineVisible);
    return {
      tag: el.tagName.toLowerCase(),
      label,
      id: el.id,
      inDialog: Boolean(el.closest('[role="dialog"]')),
      focusVisible,
      focusVisibleMatch,
      matchesFocus: el.matches(":focus"),
      matchesFocusWithin: el.matches(":focus-within"),
      activeTag: document.activeElement?.tagName ?? "",
      sameNode: document.activeElement === el,
      boxShadow: style.boxShadow,
      outline: `${style.outlineStyle} ${style.outlineWidth} ${style.outlineColor}`,
    };
  });
}

type TabTarget = { label?: string | RegExp; id?: string };

function matchesTarget(info: ActiveInfo, target: TabTarget): boolean {
  if (target.id !== undefined && info.id !== target.id) return false;
  if (target.label !== undefined) {
    if (typeof target.label === "string") {
      if (info.label !== target.label) return false;
    } else if (!target.label.test(info.label)) {
      return false;
    }
  }
  return true;
}

async function resetFocus(page: Page): Promise<void> {
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
}

async function tabUntil(
  page: Page,
  target: TabTarget,
  options: { max?: number; fromStart?: boolean; requireFocusRing?: boolean } = {}
): Promise<{ active: ActiveInfo; visited: ActiveInfo[] }> {
  const max = options.max ?? 160;
  if (options.fromStart !== false) {
    await resetFocus(page);
  }
  const visited: ActiveInfo[] = [];
  for (let i = 0; i < max; i++) {
    await page.keyboard.press("Tab");
    const active = await readActive(page);
    visited.push(active);
    // Tab past the document end wraps through body. Skip it and continue.
    if (active.tag === "body") continue;
    if (options.requireFocusRing !== false) {
      expect(
        active.focusVisible,
        `Focus ring missing on "${active.label}" (${active.tag}) at tab step ${i + 1}: ${JSON.stringify(active)}`
      ).toBe(true);
    }
    if (matchesTarget(active, target)) {
      return { active, visited };
    }
  }
  throw new Error(
    `Tab target ${JSON.stringify(target)} not reached in ${max} tabs. ` +
      `Visited: ${JSON.stringify(visited.map((v) => v.label))}`
  );
}

async function expectDialogEntryAndContainment(
  page: Page,
  dialogName: string | RegExp,
  tabs = 12
): Promise<void> {
  const dialog = page.getByRole("dialog", { name: dialogName });
  await expect(dialog).toBeVisible();
  await expect
    .poll(async () => (await readActive(page)).inDialog, {
      message: `Focus did not move into dialog ${String(dialogName)}`,
    })
    .toBe(true);
  for (let i = 0; i < tabs; i++) {
    await page.keyboard.press("Tab");
    const active = await readActive(page);
    expect(
      active.inDialog,
      `Focus left dialog ${String(dialogName)} on Tab ${i + 1}: "${active.label}"`
    ).toBe(true);
    expect(
      active.focusVisible,
      `Focus ring missing inside dialog ${String(dialogName)}: ${JSON.stringify(active)}`
    ).toBe(true);
  }
}

async function tagFocusedTrigger(page: Page): Promise<void> {
  await page.evaluate(() => {
    const el = document.activeElement as HTMLElement | null;
    if (el) el.dataset.kbTrigger = "1";
  });
}

async function expectFocusReturnedToTrigger(page: Page, trigger: string): Promise<void> {
  await expect
    .poll(
      async () =>
        page.evaluate(() => {
          const el = document.activeElement as HTMLElement | null;
          return el?.dataset.kbTrigger === "1";
        }),
      { message: `Focus did not return to ${trigger}` }
    )
    .toBe(true);
}

function loadAccountValues(): Record<string, string> {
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

async function tokens(request: any) {
  const values = loadAccountValues();
  const adminToken = await apiLogin(
    request,
    values.E2E_ADMIN_EMAIL,
    values.E2E_ADMIN_PASSWORD
  );
  const studentEmail =
    values.E2E_STUDENT_A_EMAIL_ACTUAL || values.E2E_STUDENT_A_EMAIL;
  const studentToken = await apiLogin(
    request,
    studentEmail,
    values.E2E_STUDENT_A_PASSWORD
  );
  const me = await fetchJson<{ id: string }>(request, studentToken, "/auth/me");
  return { adminToken, studentToken, studentId: me.id };
}

async function createGradedScenario(request: any, resources: any, suffix: string) {
  const { adminToken, studentToken, studentId } = await tokens(request);
  const setup = await createEligibleAttemptSetup(request, {
    adminToken,
    studentToken,
    studentUserId: studentId,
    adminUserId: manifest.adminUserId,
    resources,
    suffix,
  });
  const mc = setup.questionByType("multiple_choice");
  await saveAnswer(request, studentToken, setup.sessionId, mc.id, {
    selected_option_ids: [mc.options.Blue],
  });
  const long = setup.questionByType("long_answer");
  await saveAnswer(request, studentToken, setup.sessionId, long.id, {
    text_answer: "Blue light scatters more in the atmosphere.",
  });
  await submitAttempt(request, studentToken, setup.sessionId);
  await autoGrade(request, adminToken, setup.attemptId);
  return { setup, adminToken, studentToken, long };
}

const SELECT_ALL = process.platform === "darwin" ? "Meta+A" : "Control+A";

test.describe.serial("EX-8 keyboard accessibility", () => {
  test("login is operable with keyboard only and shows visible focus", async ({ page }) => {
    const values = loadAccountValues();
    await page.goto("/login");
    await expect(page.locator("#email")).toBeVisible();

    await tabUntil(page, { id: "email" });
    await page.keyboard.type("not-an-email");
    await page.keyboard.press("Tab");
    const afterEmail = await readActive(page);
    expect(afterEmail.id).toBe("password");
    await page.keyboard.press("Tab");
    const showPassword = await readActive(page);
    expect(showPassword.label).toBe("Show password");
    await page.keyboard.press("Tab");
    const signIn = await readActive(page);
    expect(signIn.label).toBe("Sign in");
    await page.keyboard.press("Enter");
    await expect(page.getByText("Enter a valid email address.")).toBeVisible();
    await expect(page.locator("#email")).toHaveAttribute("aria-invalid", "true");

    await page.locator("#email").focus();
    await page.keyboard.press(SELECT_ALL);
    await page.keyboard.type(values.E2E_ADMIN_EMAIL);
    await page.keyboard.press("Tab");
    await page.keyboard.type(values.E2E_ADMIN_PASSWORD);
    await page.keyboard.press("Enter");
    await page.waitForURL(/\/admin\/dashboard$/);
  });

  test("admin exam detail, edit dialog, and question editor work with keyboard", async ({
    page,
    request,
    loginAsRole,
    resources,
  }) => {
    const values = loadAccountValues();
    const adminToken = await apiLogin(
      request,
      values.E2E_ADMIN_EMAIL,
      values.E2E_ADMIN_PASSWORD
    );
    const created = await createDraftExamWithQuestions(
      request,
      adminToken,
      resources,
      manifest.adminUserId,
      "keyboard admin"
    );
    await loginAsRole(page, "admin");
    await page.goto(`/admin/exams/${created.examId}`);
    await expect(page.getByRole("heading", { level: 1, name: created.title })).toBeVisible();
    await expect(page.getByText("Which color is the sky?").first()).toBeVisible();

    // Skip link is the first keyboard stop and moves focus to main content.
    await tabUntil(page, { label: "Skip to main content" });
    await page.keyboard.press("Enter");
    await expect
      .poll(async () => (await readActive(page)).id)
      .toBe("main-content");

    // Logical main-content order: back link, then page actions.
    const editStep = await tabUntil(page, { label: "Edit" }, { fromStart: false });
    expect(editStep.visited.map((v) => v.label)).toContain("Back to exams");
    await tagFocusedTrigger(page);
    await page.keyboard.press("Enter");
    await expectDialogEntryAndContainment(page, "Edit exam");
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expectFocusReturnedToTrigger(page, "Edit");

    // Validation error is exposed and keeps the dialog open.
    await page.keyboard.press("Enter");
    await expectDialogEntryAndContainment(page, "Edit exam", 2);
    await tabUntil(page, { id: "exam-title" }, { fromStart: false });
    await page.keyboard.press(SELECT_ALL);
    await page.keyboard.press("Backspace");
    await tabUntil(page, { label: "Save changes" }, { fromStart: false });
    await page.keyboard.press("Enter");
    await expect(page.getByText("Title is required.")).toBeVisible();
    await expect(page.locator("#exam-title")).toHaveAttribute("aria-invalid", "true");
    await expect(page.getByRole("dialog", { name: "Edit exam" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);

    // Add a question with keyboard only; Escape closes the open select first.
    await tabUntil(page, { label: "Add question" });
    await tagFocusedTrigger(page);
    await page.keyboard.press("Enter");
    await expectDialogEntryAndContainment(page, "Add question", 4);
    await tabUntil(page, { id: "question-type" }, { fromStart: false });
    await page.keyboard.press("Enter");
    await expect(page.getByRole("listbox")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("listbox")).toHaveCount(0);
    await expect(page.getByRole("dialog", { name: "Add question" })).toBeVisible();
    await tabUntil(page, { label: "Prompt" }, { fromStart: false });
    await page.keyboard.type("Keyboard created question");
    await tabUntil(page, { label: "Marks" }, { fromStart: false });
    await page.keyboard.press(SELECT_ALL);
    await page.keyboard.type("2");
    await tabUntil(page, { label: "Required" }, { fromStart: false });
    const requiredBefore = await page.locator("#question-required").isChecked();
    await page.keyboard.press("Space");
    await expect(page.locator("#question-required")).toBeChecked({
      checked: !requiredBefore,
    });
    await tabUntil(page, { label: "Create question" }, { fromStart: false });
    await page.keyboard.press("Enter");
    await expect(page.getByText("Question created.").first()).toBeVisible();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expectFocusReturnedToTrigger(page, "Add question");
    await expect(page.getByText("Keyboard created question").first()).toBeVisible();

    // Edit the multiple-choice question and operate the option controls.
    const firstQuestion = page
      .locator("li")
      .filter({ hasText: "Which color is the sky?" })
      .first();
    await expect(firstQuestion).toBeVisible();
    await tabUntil(page, { label: "Edit question" });
    expect((await readActive(page)).label).toBe("Edit question");
    await tagFocusedTrigger(page);
    await page.keyboard.press("Enter");
    await expectDialogEntryAndContainment(page, "Edit question", 4);
    const firstEditOption = await tabUntil(page, { label: "Edit option" }, { fromStart: false });
    const editOptionSteps = firstEditOption.visited.map((v) => v.label);
    expect(editOptionSteps).toContain("Move option down");
    await page.keyboard.press("Enter");
    const afterEditOption = await readActive(page);
    // Regression check: focus must move into the option text field.
    expect(afterEditOption.label).toBe("Edit option text");
    await page.keyboard.press(SELECT_ALL);
    await page.keyboard.type("Blue (edited)");
    const editDialog = page.getByRole("dialog", { name: "Edit question" });
    await expect(editDialog.getByRole("button", { name: "Save", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Save", exact: true }).press("Enter");
    await expect(page.getByText("Option updated.").first()).toBeVisible();
    await expect(page.getByText("Blue (edited)").first()).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expectFocusReturnedToTrigger(page, "Edit question");
  });

  test("student session detail and exam attempt work with keyboard", async ({
    page,
    request,
    loginAsRole,
    resources,
  }) => {
    const { adminToken, studentToken, studentId } = await tokens(request);
    const setup = await createEligibleAttemptSetup(request, {
      adminToken,
      studentToken,
      studentUserId: studentId,
      adminUserId: manifest.adminUserId,
      resources,
      suffix: "keyboard student",
      startAttempt: false,
    });

    await loginAsRole(page, "studentA");
    await page.goto(`/student/exams/${setup.sessionId}`);
    await expect(page.getByText(setup.title).first()).toBeVisible();
    await tabUntil(page, { label: "Start exam" });
    await page.keyboard.press("Enter");
    await page.waitForURL(new RegExp(`/student/exams/${setup.sessionId}/attempt$`));
    await expect(page.getByRole("heading", { level: 1, name: setup.title })).toBeVisible();

    // Pre-start card: Start exam button is reachable and starts with Enter.
    await tabUntil(page, { label: "Start exam" });
    await page.keyboard.press("Enter");
    await expect(page.getByText("Which color is the sky?").first()).toBeVisible();

    // Answer a radio group with arrow keys and observe the live save status.
    await tabUntil(page, { label: /Blue/ });
    await page.keyboard.press("ArrowDown");
    await expect(page.getByRole("radio", { name: /Green/ }).first()).toBeChecked();
    await expect(page.getByText("Saved", { exact: true }).first()).toBeVisible();
    const liveRegions = page.locator('[aria-live="polite"]');
    await expect(liveRegions.filter({ hasText: "Saved" }).first()).toBeVisible();

    // Text answer via keyboard; blur triggers save.
    await tabUntil(page, { label: "Answer for question 4" });
    await page.keyboard.type("Paris");
    await page.keyboard.press("Tab");
    await expect(liveRegions.filter({ hasText: "Saved" }).first()).toBeVisible();

    // Submission confirmation: focus entry, containment, Escape restore, confirm.
    await tabUntil(page, { label: "Submit exam" });
    await tagFocusedTrigger(page);
    await page.keyboard.press("Enter");
    await expectDialogEntryAndContainment(page, "Submit exam");
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expectFocusReturnedToTrigger(page, "Submit exam");
    await page.keyboard.press("Enter");
    await expectDialogEntryAndContainment(page, "Submit exam", 2);
    await tabUntil(page, { label: "Submit" }, { fromStart: false });
    await page.keyboard.press("Enter");
    await expect(page.getByText(/finalized \(submitted\)/)).toBeVisible();
    await expect(page.getByText("Status: submitted")).toBeVisible();

    // Finalized state is read-only and disabled controls are not tabbable.
    await expect(page.getByRole("radio", { name: /Blue/ }).first()).toBeDisabled();
    await expect(page.getByLabel("Answer for question 4")).toBeDisabled();
    await expect(page.getByRole("button", { name: "Submit exam" })).toHaveCount(0);
    const cycle = await tabUntil(page, { label: /Open account menu/ });
    expect(
      cycle.visited.some((v) =>
        /Blue|Answer for question 4|Submit exam/.test(v.label)
      )
    ).toBe(false);
    await tagFocusedTrigger(page);
    await page.keyboard.press("Enter");
    const menu = page.getByRole("menu");
    await expect(menu).toBeVisible();
    await expect.poll(async () => (await readActive(page)).label).toBe("Sign out");
    await page.keyboard.press("Escape");
    await expect(menu).toHaveCount(0);
    await expectFocusReturnedToTrigger(page, "Open account menu");
  });

  test("manual grading and grade correction work with keyboard", async ({
    page,
    request,
    loginAsRole,
    resources,
  }) => {
    const { setup } = await createGradedScenario(request, resources, "keyboard grading");
    await loginAsRole(page, "admin");
    await page.goto(`/admin/grading/${setup.attemptId}`);
    await expect(page.getByRole("heading", { name: "Manual grading" })).toBeVisible();
    await expect(
      page.getByRole("button", { name: "Pending", exact: true })
    ).toHaveAttribute("aria-pressed", "true");

    await tabUntil(page, { label: "Pending" });
    await tabUntil(page, { label: /Explain why the sky is blue/ }, { fromStart: false });
    await page.keyboard.press("Enter");
    await expect(page.getByRole("button", { name: /Explain why the sky is blue/ })).toHaveAttribute(
      "aria-pressed",
      "true"
    );
    await tabUntil(page, { label: "Marks" }, { fromStart: false });
    await page.keyboard.type("6");
    await tabUntil(page, { label: "Feedback" }, { fromStart: false });
    await page.keyboard.type("Good explanation.");
    await tabUntil(page, { label: "Save grade" }, { fromStart: false });
    await page.keyboard.press("Enter");
    await expect(page.getByText("Marks must be between 0 and 5.").first()).toBeVisible();
    await expect(page.locator("#marks")).toHaveAttribute("aria-invalid", "true");
    await expect(page.getByText("Marks must be between 0 and 5.").first()).toHaveAttribute(
      "role",
      "alert"
    );

    // Correct the marks with keyboard and save.
    await page.keyboard.press("Shift+Tab");
    await page.keyboard.press("Shift+Tab");
    const marksFocused = await readActive(page);
    expect(marksFocused.id).toBe("marks");
    await page.keyboard.press(SELECT_ALL);
    await page.keyboard.type("4");
    await tabUntil(page, { label: "Save grade" }, { fromStart: false });
    await page.keyboard.press("Enter");
    await expect(page.getByText("Grade saved.").first()).toBeVisible();

    // Filter to completed questions with keyboard, then correct the grade.
    await tabUntil(page, { label: "Completed" });
    await page.keyboard.press("Space");
    await expect(
      page.getByRole("button", { name: "Completed", exact: true })
    ).toHaveAttribute("aria-pressed", "true");
    await tabUntil(page, { label: /Explain why the sky is blue/ }, { fromStart: false });
    await page.keyboard.press("Enter");
    await tabUntil(page, { id: "marks" }, { fromStart: false });
    await page.keyboard.press(SELECT_ALL);
    await page.keyboard.type("5");
    await tabUntil(page, { label: "Save grade" }, { fromStart: false });
    await tagFocusedTrigger(page);
    await page.keyboard.press("Enter");
    await expectDialogEntryAndContainment(page, "Overwrite grade");
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expectFocusReturnedToTrigger(page, "Save grade");

    await page.keyboard.press("Enter");
    await expectDialogEntryAndContainment(page, "Overwrite grade", 2);
    await tabUntil(page, { label: "Save" }, { fromStart: false });
    await page.keyboard.press("Enter");
    await expect(page.getByText("Grade saved.").first()).toBeVisible();
    await expect(page.getByText(/Total: 7 \/ 17/)).toBeVisible();
  });

  test("result finalization and publication work with keyboard", async ({
    page,
    request,
    loginAsRole,
    resources,
  }) => {
    const { setup, adminToken, long } = await createGradedScenario(
      request,
      resources,
      "keyboard results"
    );
    const gradeRes = await request.put(
      `${API}/exam-attempts/${setup.attemptId}/manual-grading/questions/${long.id}`,
      {
        data: { awarded_marks: 4, feedback: "Good explanation." },
        headers: authHeaders(adminToken),
      }
    );
    expect(gradeRes.ok()).toBeTruthy();

    await loginAsRole(page, "admin");
    await page.goto("/admin/results");
    await expect(page.getByRole("heading", { name: "Result finalization" })).toBeVisible();
    const titlePattern = new RegExp(
      setup.title.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
    );
    await tabUntil(page, { label: titlePattern }, { requireFocusRing: true });
    await page.keyboard.press("Enter");
    const finalizeButton = page.getByRole("button", { name: "Finalize" });
    await expect(finalizeButton).toBeVisible();
    await tabUntil(page, { label: "Finalize" });
    await page.keyboard.press("Enter");
    await expect(page.getByText("Result finalized.").first()).toBeVisible();

    await tabUntil(page, { label: "Publish" });
    await tagFocusedTrigger(page);
    await page.keyboard.press("Enter");
    await expectDialogEntryAndContainment(page, "Publish result");
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expectFocusReturnedToTrigger(page, "Publish");

    await page.keyboard.press("Enter");
    await expectDialogEntryAndContainment(page, "Publish result", 2);
    await tabUntil(page, { label: "Publish" }, { fromStart: false });
    await page.keyboard.press("Enter");
    await expect(page.getByText("Result published.").first()).toBeVisible();
    await expect(page.getByRole("button", { name: "Publish", exact: true })).toBeDisabled();
    await expect(page.getByRole("button", { name: "Finalize", exact: true })).toBeEnabled();
  });
});
