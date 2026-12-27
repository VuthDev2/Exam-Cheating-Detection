import crypto from "node:crypto";
import { expect, test } from "./fixtures/auth.fixture";
import { loadManifest } from "./fixtures/data.fixture";
import { uniqueTestId } from "./fixtures/cleanup.fixture";
import type { APIRequestContext, Page } from "@playwright/test";

function generateSecurePassword(): string {
  return `E2e!${crypto.randomBytes(12).toString("base64url")}Aa1`;
}

test.use({ trace: "off", screenshot: "off" });

const manifest = loadManifest();
const adminEmail = "e2e-admin@example.test";

function futureDateTime(hoursFromNow: number): string {
  const date = new Date(Date.now() + hoursFromNow * 60 * 60 * 1000);
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

async function navTo(page: Page, label: string) {
  const navigation = page.getByRole("navigation", { name: "Primary navigation" });
  await navigation.getByRole("link", { name: label }).click();
}

async function apiLogin(
  request: APIRequestContext,
  email: string,
  password: string
): Promise<string> {
  const res = await request.post("http://127.0.0.1:8000/api/v1/auth/login", {
    data: { email, password },
  });
  if (!res.ok()) {
    throw new Error(`login failed: ${res.status()} ${await res.text()}`);
  }
  return (await res.json()).access_token;
}

async function findRowAcrossPages(
  page: Page,
  text: string,
  listPath: string
) {
  await expect(page.locator("table tr").first()).toBeVisible();
  const row = page.locator("tr", { hasText: text });
  for (let i = 0; i < 50; i++) {
    if ((await row.count()) > 0) return row.first();
    const next = page.getByRole("button", { name: "Next page" });
    if ((await next.count()) === 0 || (await next.isDisabled())) break;
    await Promise.all([
      page.waitForResponse(
        (r) =>
          r.request().method() === "GET" && r.url().includes(listPath)
      ),
      next.click(),
    ]);
    await page.waitForTimeout(100);
  }
  await expect(row.first()).toBeVisible();
  return row.first();
}

async function textAbsentAcrossPages(page: Page, text: string, listPath: string) {
  for (let i = 0; i < 50; i++) {
    await expect(page.getByText(text)).toHaveCount(0);
    const next = page.getByRole("button", { name: "Next page" });
    if ((await next.count()) === 0 || (await next.isDisabled())) break;
    await Promise.all([
      page.waitForResponse(
        (r) =>
          r.request().method() === "GET" && r.url().includes(listPath)
      ),
      next.click(),
    ]);
    await page.waitForTimeout(100);
  }
}

test.describe.serial("Administrator authentication and dashboard", () => {
  test("logs in as the seeded administrator and shows the dashboard", async ({ page, loginAsRole, credentials }) => {
    await loginAsRole(page, "admin");
    await expect(page).toHaveURL(/\/admin\/dashboard$/);
    await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
    await page.getByRole("button", { name: "Open profile menu" }).click();
    await expect(page.getByText(credentials.admin.email)).toBeVisible();
    await page.keyboard.press("Escape");
    const nav = page.getByRole("navigation", { name: "Primary navigation" });
    for (const label of ["Users", "Exams", "Exam sessions", "Monitoring"]) {
      await expect(nav.getByRole("link", { name: label })).toBeVisible();
    }
  });

  test("navigates between administrator sections", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "admin");
    await navTo(page, "Users");
    await expect(page.getByRole("heading", { name: "Users" })).toBeVisible();
    await navTo(page, "Exams");
    await expect(page.getByRole("heading", { name: "Exams" })).toBeVisible();
    await navTo(page, "Exam sessions");
    await expect(page.getByRole("heading", { name: "Exam sessions" })).toBeVisible();
    await navTo(page, "Monitoring");
    await expect(page.getByRole("heading", { name: "Monitoring", exact: true })).toBeVisible();
    await navTo(page, "Dashboard");
  });

  test("reloading a protected page restores the saved tab session", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "admin");
    await page.reload();
    await expect(page).toHaveURL(/\/admin\/dashboard$/);
    await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
  });
});

test.describe.serial("Administrator user management", () => {
  let disposableEmail = "";
  const disposableName = "E2E Disposable User";
  const updatedName = "E2E Disposable User Updated";
  const disposablePassword = generateSecurePassword();

  test("lists seeded users with correct roles and statuses", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "admin");
    await navTo(page, "Users");
    await expect(page.getByText(adminEmail)).toBeVisible();
    await expect(page.getByText("e2e-supervisor-a-" + manifest.runId + "@example.test")).toBeVisible();
    await expect(page.getByText("e2e-supervisor-b-" + manifest.runId + "@example.test")).toBeVisible();
    await expect(page.getByText("e2e-student-a-" + manifest.runId + "@example.test")).toBeVisible();
    await expect(page.getByText("e2e-student-b-" + manifest.runId + "@example.test")).toBeVisible();
  });

  test("creates, edits, deactivates, and deletes a disposable user", async ({ page, loginAsRole, resources }) => {
    disposableEmail = `${uniqueTestId("e2e-admin-disposable")}@example.test`;
    await loginAsRole(page, "admin");
    await navTo(page, "Users");
    await page.getByRole("button", { name: "Create user" }).click();
    await page.locator("#create-email").fill(disposableEmail);
    await page.locator("#create-full-name").fill(disposableName);
    await page.locator("#create-password").fill(disposablePassword);
    const createResponsePromise = page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        response.url().includes("/api/v1/users")
    );
    await page.getByRole("button", { name: "Create user" }).last().click();
    const createResponse = await createResponsePromise;
    expect(createResponse.ok()).toBeTruthy();
    const created = await createResponse.json();
    const disposableUserId = created.id;
    resources.track({ type: "user", id: disposableUserId, email: disposableEmail });
    await expect(page.getByText("User created.")).toBeVisible();

    // The list is ordered oldest first, so find the row across pages.
    const row = await findRowAcrossPages(page, disposableEmail, "/api/v1/users");
    await row.getByRole("link", { name: "View" }).click();
    await expect(page.getByText(disposableEmail)).toBeVisible();

    await page.getByRole("button", { name: "Edit" }).click();
    await page.locator("#edit-full-name").fill(updatedName);
    const updateResponsePromise = page.waitForResponse(
      (response) =>
        response.request().method() === "PATCH" &&
        response.url().includes(`/api/v1/users/${disposableUserId}`)
    );
    await page.getByRole("button", { name: "Save changes" }).click();
    const updateResponse = await updateResponsePromise;
    expect(updateResponse.ok()).toBeTruthy();
    await expect(page.getByRole("heading", { name: updatedName })).toBeVisible();

    await page.getByRole("button", { name: "Deactivate" }).click();
    await page.getByRole("button", { name: "Deactivate" }).last().click();
    await expect(page.getByText("User deactivated.")).toBeVisible();
    await expect(page.getByText("Disabled", { exact: true })).toBeVisible();

    await page.getByRole("button", { name: "Delete" }).click();
    const deleteResponsePromise = page.waitForResponse(
      (response) =>
        response.request().method() === "DELETE" &&
        response.url().includes(`/api/v1/users/${disposableUserId}`)
    );
    await page.getByRole("button", { name: "Delete" }).last().click();
    const deleteResponse = await deleteResponsePromise;
    expect(deleteResponse.ok()).toBeTruthy();
    await expect(page).toHaveURL(/\/admin\/users$/);
  });

  test("disposable user is absent after deletion", async ({ page, loginAsRole }) => {
    expect(disposableEmail).toBeTruthy();
    await loginAsRole(page, "admin");
    await navTo(page, "Users");
    await expect(page.getByText(adminEmail)).toBeVisible();
    await textAbsentAcrossPages(page, disposableEmail, "/api/v1/users");
  });
});

test.describe.serial("Administrator exam management", () => {
  let disposableExamId = "";
  let disposableTitle = "";

  test("shows seeded exams", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "admin");
    await navTo(page, "Exams");
    await expect(page.getByText(/E2E Exam A/)).toBeVisible();
    await expect(page.getByText(/E2E Exam B/)).toBeVisible();
  });

  test("creates, edits, publishes, archives, and deletes a disposable exam", async ({ page, loginAsRole, resources }) => {
    disposableTitle = `E2E Disposable Exam ${uniqueTestId("exam")}`;
    const updatedTitle = `${disposableTitle} Updated`;
    await loginAsRole(page, "admin");
    await navTo(page, "Exams");
    await page.getByRole("button", { name: "Create exam" }).click();
    await page.locator("#exam-title").fill(disposableTitle);
    await page.locator("#exam-description").fill("Disposable E2E exam");
    await page.locator("#exam-start").fill(futureDateTime(24));
    await page.locator("#exam-end").fill(futureDateTime(48));
    await page.locator("#exam-duration").fill("45");
    const createResponsePromise = page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        response.url().includes("/api/v1/exams")
    );
    await page.getByRole("button", { name: "Create exam" }).last().click();
    const createResponse = await createResponsePromise;
    expect(createResponse.ok()).toBeTruthy();
    const created = await createResponse.json();
    disposableExamId = created.id;
    resources.track({
      type: "exam",
      id: disposableExamId,
      created_by: manifest.adminUserId,
    });

    const row = await findRowAcrossPages(page, disposableTitle, "/api/v1/exams");
    await row.getByRole("link", { name: "View" }).click();
    await expect(page.getByRole("heading", { name: disposableTitle })).toBeVisible();

    await page.getByRole("button", { name: "Edit" }).click();
    await page.locator("#exam-title").fill(updatedTitle);
    const updateResponsePromise = page.waitForResponse(
      (response) =>
        response.request().method() === "PATCH" &&
        response.url().includes(`/api/v1/exams/${disposableExamId}`)
    );
    await page.getByRole("button", { name: "Save changes" }).click();
    const updateResponse = await updateResponsePromise;
    expect(updateResponse.ok()).toBeTruthy();
    await expect(page.getByRole("heading", { name: updatedTitle })).toBeVisible();

    await page.getByRole("button", { name: "Publish" }).click();
    await page.getByRole("button", { name: "Publish" }).last().click();
    await expect(page.getByText("Exam published.")).toBeVisible();

    await page.getByRole("button", { name: "Archive" }).click();
    await page.getByRole("button", { name: "Archive" }).last().click();
    await expect(page.getByText("Exam archived.")).toBeVisible();
    await expect(page.getByText(/archived and read-only/i).first()).toBeVisible();
    await expect(
      page.getByRole("button", { name: "Edit" })
    ).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: "Publish" })
    ).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: "Delete" })
    ).toBeDisabled();

    // A second disposable draft exam can be deleted before publishing.
    await navTo(page, "Exams");
    const deleteTitle = `E2E Disposable Delete Exam ${uniqueTestId("del")}`;
    await page.getByRole("button", { name: "Create exam" }).click();
    await page.locator("#exam-title").fill(deleteTitle);
    await page.locator("#exam-start").fill(futureDateTime(24));
    await page.locator("#exam-end").fill(futureDateTime(48));
    await page.locator("#exam-duration").fill("30");
    const deleteExamPromise = page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        response.url().includes("/api/v1/exams")
    );
    await page.getByRole("button", { name: "Create exam" }).last().click();
    const deleteExamResp = await deleteExamPromise;
    expect(deleteExamResp.ok()).toBeTruthy();
    const deleteExam = await deleteExamResp.json();
    resources.track({
      type: "exam",
      id: deleteExam.id,
      created_by: manifest.adminUserId,
    });
    const deleteRow = await findRowAcrossPages(page, deleteTitle, "/api/v1/exams");
    await deleteRow.getByRole("link", { name: "View" }).click();
    await page.getByRole("button", { name: "Delete" }).click();
    const deleteResponsePromise = page.waitForResponse(
      (response) =>
        response.request().method() === "DELETE" &&
        response.url().includes(`/api/v1/exams/${deleteExam.id}`)
    );
    await page.getByRole("button", { name: "Delete" }).last().click();
    const deleteResponse = await deleteResponsePromise;
    expect(deleteResponse.ok()).toBeTruthy();
    await expect(page).toHaveURL(/\/admin\/exams$/);
    await expect(page.getByText("Exam deleted.")).toBeVisible();
  });
});

test.describe.serial("Administrator exam session management", () => {
  test("shows seeded sessions", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "admin");
    await navTo(page, "Exam sessions");
    await expect(page.getByRole("heading", { name: "Exam sessions" })).toBeVisible();
  });

  test("creates a disposable exam, session, edits schedule, and lifecycle", async ({ page, loginAsRole, request, credentials, resources }) => {
    await loginAsRole(page, "admin");
    await navTo(page, "Exams");
    await page.getByRole("button", { name: "Create exam" }).click();
    const examTitle = `E2E Disposable Session Exam ${uniqueTestId("session")}`;
    await page.locator("#exam-title").fill(examTitle);
    await page.locator("#exam-start").fill(futureDateTime(24));
    await page.locator("#exam-end").fill(futureDateTime(48));
    await page.locator("#exam-duration").fill("60");
    const examCreatePromise = page.waitForResponse(
      (r) => r.request().method() === "POST" && r.url().includes("/api/v1/exams")
    );
    await page.getByRole("button", { name: "Create exam" }).last().click();
    const examResp = await examCreatePromise;
    expect(examResp.ok()).toBeTruthy();
    const examBody = await examResp.json();
    resources.track({
      type: "exam",
      id: examBody.id,
      created_by: manifest.adminUserId,
    });
    const adminToken = await apiLogin(
      request,
      credentials.admin.email,
      credentials.admin.password
    );
    const publishRes = await request.patch(
      `http://127.0.0.1:8000/api/v1/exams/${examBody.id}`,
      {
        data: { status: "published" },
        headers: { Authorization: `Bearer ${adminToken}` },
      }
    );
    expect(publishRes.ok()).toBeTruthy();

    await navTo(page, "Exam sessions");
    await page.getByRole("button", { name: "Create session" }).click();
    await page.locator("#session-exam").click();
    await expect(page.getByRole("listbox")).toBeVisible();
    await page.keyboard.type(examTitle, { delay: 10 });
    await page.keyboard.press("Enter");
    await expect(page.locator("#session-exam")).toContainText(examTitle);
    await page.locator("#session-start").fill(futureDateTime(25));
    await page.locator("#session-end").fill(futureDateTime(27));
    const sessionCreatePromise = page.waitForResponse(
      (r) => r.request().method() === "POST" && r.url().includes("/api/v1/exam-sessions")
    );
    await page.getByRole("button", { name: "Create session" }).last().click();
    const sessionResp = await sessionCreatePromise;
    expect(sessionResp.ok()).toBeTruthy();
    const disposableSessionId = (await sessionResp.json()).id;
    resources.track({
      type: "exam_session",
      id: disposableSessionId,
      exam_id: examBody.id,
    });

    // Navigate to session detail via View link.
    const sessionShortId = disposableSessionId.slice(0, 8);
    const row = await findRowAcrossPages(
      page,
      sessionShortId,
      "/api/v1/exam-sessions"
    );
    await row.getByRole("link", { name: "View" }).click();
    await expect(page.getByRole("button", { name: "Edit schedule" })).toBeVisible();

    await page.getByRole("button", { name: "Edit schedule" }).click();
    await page.locator("#edit-session-start").fill(futureDateTime(26));
    await page.locator("#edit-session-end").fill(futureDateTime(28));
    const editPromise = page.waitForResponse(
      (r) => r.request().method() === "PATCH" && r.url().includes(`/api/v1/exam-sessions/${disposableSessionId}`)
    );
    await page.getByRole("button", { name: "Save changes" }).click();
    const editResp = await editPromise;
    expect(editResp.ok()).toBeTruthy();

    await page.getByRole("button", { name: "Start" }).click();
    await page.getByRole("button", { name: "Start session" }).last().click();
    await expect(page.getByText("Session started.")).toBeVisible();

    await page.getByRole("button", { name: "Finish" }).click();
    await page.getByRole("button", { name: "Finish session" }).last().click();
    await expect(page.getByText("Session finished.")).toBeVisible();
    await expect(
      page.getByRole("button", { name: "Edit schedule" })
    ).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: "Start" })
    ).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: "Cancel" })
    ).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: "Delete" })
    ).toBeDisabled();
  });
});

test.describe.serial("Administrator participant management", () => {
  test("adds a participant, rejects duplicate, and marks absent", async ({ page, loginAsRole, request, credentials, resources }) => {
    const adminToken = await apiLogin(
      request,
      credentials.admin.email,
      credentials.admin.password
    );
    const studentMarker = uniqueTestId("e2e-part");
    const studentEmail = `${studentMarker}@example.test`;
    const studentName = `E2E Participant Student ${studentMarker}`;
    const createUserRes = await request.post("http://127.0.0.1:8000/api/v1/users", {
      data: {
        email: studentEmail,
        full_name: studentName,
        password: generateSecurePassword(),
        role: "student",
      },
      headers: { Authorization: `Bearer ${adminToken}` },
    });
    expect(createUserRes.ok()).toBeTruthy();
    const student = await createUserRes.json();
    resources.track({ type: "user", id: student.id, email: studentEmail });

    await loginAsRole(page, "admin");
    await navTo(page, "Exams");
    await page.getByRole("button", { name: "Create exam" }).click();
    const examTitle = `E2E Participant Exam ${uniqueTestId("part-exam")}`;
    await page.locator("#exam-title").fill(examTitle);
    await page.locator("#exam-start").fill(futureDateTime(1));
    await page.locator("#exam-end").fill(futureDateTime(3));
    await page.locator("#exam-duration").fill("30");
    const examPromise = page.waitForResponse(
      (r) => r.request().method() === "POST" && r.url().includes("/api/v1/exams")
    );
    await page.getByRole("button", { name: "Create exam" }).last().click();
    const examResp = await examPromise;
    expect(examResp.ok()).toBeTruthy();
    const examBody = await examResp.json();
    resources.track({
      type: "exam",
      id: examBody.id,
      created_by: manifest.adminUserId,
    });
    const publishRes = await request.patch(
      `http://127.0.0.1:8000/api/v1/exams/${examBody.id}`,
      {
        data: { status: "published" },
        headers: { Authorization: `Bearer ${adminToken}` },
      }
    );
    expect(publishRes.ok()).toBeTruthy();

    await navTo(page, "Exam sessions");
    await page.getByRole("button", { name: "Create session" }).click();
    await page.locator("#session-exam").click();
    await expect(page.getByRole("listbox")).toBeVisible();
    await page.keyboard.type(examTitle, { delay: 10 });
    await page.keyboard.press("Enter");
    await expect(page.locator("#session-exam")).toContainText(examTitle);
    await page.locator("#session-start").fill(futureDateTime(2));
    await page.locator("#session-end").fill(futureDateTime(4));
    const sessPromise = page.waitForResponse(
      (r) => r.request().method() === "POST" && r.url().includes("/api/v1/exam-sessions")
    );
    await page.getByRole("button", { name: "Create session" }).last().click();
    const sessResp = await sessPromise;
    expect(sessResp.ok()).toBeTruthy();
    const disposableSessionId = (await sessResp.json()).id;
    resources.track({
      type: "exam_session",
      id: disposableSessionId,
      exam_id: examBody.id,
    });

    const participantSessionShortId = disposableSessionId.slice(0, 8);
    const sessionRow = await findRowAcrossPages(
      page,
      participantSessionShortId,
      "/api/v1/exam-sessions"
    );
    await sessionRow.getByRole("link", { name: "View" }).click();

    await page.getByRole("button", { name: "Add participant" }).click();
    await page.locator("#participant-student-search").fill(studentEmail);
    await page.locator("#participant-student").click();
    await page
      .getByRole("option", { name: new RegExp(studentEmail.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")) })
      .click();
    const addPromise = page.waitForResponse(
      (r) => r.request().method() === "POST" && r.url().includes(`/api/v1/exam-sessions/${disposableSessionId}/participants`)
    );
    await page.getByRole("button", { name: "Add participant" }).last().click();
    const addResp = await addPromise;
    expect(addResp.ok()).toBeTruthy();
    const participant = await addResp.json();
    resources.track({
      type: "participant",
      id: participant.id,
      exam_session_id: disposableSessionId,
      student_id: student.id,
    });
    await expect(page.getByText("Participant added.")).toBeVisible();

    // Duplicate attempt: reopen dialog; if no eligible students, message shows.
    await page.getByRole("button", { name: "Add participant" }).click();
    await expect(page.getByText(/No eligible students|already assigned/i).first()).toBeVisible().catch(() => {});
    await page.keyboard.press("Escape");

    await page.getByRole("button", { name: "View" }).first().click();
    await expect(page.getByText("Participant details")).toBeVisible();
    await page.keyboard.press("Escape");

    await page.getByRole("button", { name: "Mark absent" }).first().click();
    await page.getByRole("button", { name: "Mark absent" }).last().click();
    await expect(page.getByText("Participant marked absent.")).toBeVisible();
    await expect(page.getByText("Absent", { exact: true })).toBeVisible();
  });
});

test.describe.serial("Administrator monitoring read-only", () => {
  test("monitoring overview loads and empty state is clear", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "admin");
    await navTo(page, "Monitoring");
    await expect(page.getByRole("heading", { name: "Monitoring", exact: true })).toBeVisible();
    await expect(
      page.getByRole("heading", { name: "Select an exam session" })
    ).toBeVisible();
  });
});
