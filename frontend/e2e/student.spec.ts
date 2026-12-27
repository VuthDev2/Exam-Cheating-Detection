import { expect, test } from "./fixtures/auth.fixture";
import { loadManifest } from "./fixtures/data.fixture";
import fs from "node:fs";
import path from "node:path";
import type { APIRequestContext, Page } from "@playwright/test";

test.use({ trace: "off", screenshot: "off" });

const manifest = loadManifest();
const STATE_PATH = path.resolve(process.cwd(), "e2e", ".student-state.json");
function readState(): { disposableSessionId?: string; studentBMonitoringId?: string } {
  try {
    return JSON.parse(fs.readFileSync(STATE_PATH, "utf8"));
  } catch {
    return {};
  }
}
function writeState(patch: Record<string, string>) {
  const current = readState();
  fs.writeFileSync(STATE_PATH, JSON.stringify({ ...current, ...patch }), "utf8");
}

const initialState = readState();
let disposableSessionId = initialState.disposableSessionId || "";
let studentBMonitoringId = initialState.studentBMonitoringId || "";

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

function authHeaders(token: string) {
  return { Authorization: `Bearer ${token}` };
}

async function navTo(page: Page, label: string) {
  const navigation = page.getByRole("navigation", { name: "Primary navigation" });
  await navigation.getByRole("link", { name: label }).click();
}



test.describe.serial("Student A authentication and access", () => {
  test("logs in as Student A and shows the dashboard", async ({ page, loginAsRole, credentials }) => {
    await loginAsRole(page, "studentA");
    await expect(page).toHaveURL(/\/student\/dashboard$/);
    await expect(page.getByText(credentials.studentA.email)).toBeVisible();
  });

  test("shows only Student A assigned sessions", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "studentA");
    await navTo(page, "My exams");
    await expect(
      page.locator(`a[href="/student/exams/${manifest.sessionAId}"]`).first()
    ).toBeVisible();
    await expect(
      page.locator(`a[href="/student/exams/${manifest.sessionBId}"]`)
    ).not.toBeVisible();
  });

  test("opens Student A session detail", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "studentA");
    await navTo(page, "My exams");
    await page.locator(`a[href="/student/exams/${manifest.sessionAId}"]`).first().click();
    await expect(page).toHaveURL(new RegExp(`/student/exams/${manifest.sessionAId}$`));
    await expect(
      page.getByRole("heading", { name: /E2E Exam A/ })
    ).toBeVisible();
  });

  test("Student A cannot access Student B session directly", async ({ request, credentials }) => {
    const tokenA = await apiLogin(request, credentials.studentA.email, credentials.studentA.password);
    const res = await request.get(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${manifest.sessionBId}`,
      { headers: authHeaders(tokenA) }
    );
    expect([403, 404]).toContain(res.status());
  });
});

test.describe.serial("Student B disposable session setup", () => {
  test("creates an eligible session for Student B", async ({ request, credentials }) => {
    // UX-2D: only administrators create, staff, and start exam sessions.
    const adminToken = await apiLogin(
      request,
      credentials.admin.email,
      credentials.admin.password
    );
    const studentToken = await apiLogin(
      request,
      credentials.studentB.email,
      credentials.studentB.password
    );
    const now = Date.now();
    const sessionRes = await request.post("http://127.0.0.1:8000/api/v1/exam-sessions", {
      data: {
        exam_id: manifest.examBId,
        scheduled_start: new Date(now - 30 * 60 * 1000).toISOString(),
        scheduled_end: new Date(now + 2 * 60 * 60 * 1000).toISOString(),
      },
      headers: authHeaders(adminToken),
    });
    if (!sessionRes.ok()) {
      throw new Error(`session create failed: ${sessionRes.status()} ${await sessionRes.text()}`);
    }
    const session = await sessionRes.json();
    disposableSessionId = session.id;
    writeState({ disposableSessionId });

    const assignRes = await request.post(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${disposableSessionId}/participants`,
      {
        data: { student_id: manifest.studentBUserId },
        headers: authHeaders(adminToken),
      }
    );
    if (!assignRes.ok()) {
      throw new Error(`assign failed: ${assignRes.status()} ${await assignRes.text()}`);
    }
    // Join is allowed only while the session is running.
    const startRes = await request.post(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${disposableSessionId}/start`,
      { headers: authHeaders(adminToken) }
    );
    if (!startRes.ok()) {
      throw new Error(`start failed: ${startRes.status()} ${await startRes.text()}`);
    }
    const started = await startRes.json();
    if (started.status !== "running") {
      throw new Error(`session did not start: ${started.status}`);
    }
    // ensure student B can see it (sanity)
    const myRes = await request.get("http://127.0.0.1:8000/api/v1/me/exam-sessions", {
      headers: authHeaders(studentToken),
    });
    if (!myRes.ok()) {
      throw new Error(`my sessions failed: ${myRes.status()}`);
    }
  });
});

test.describe.serial("Student B authentication and session access", () => {
  test("logs in as Student B and shows the dashboard", async ({ page, loginAsRole, credentials }) => {
    await loginAsRole(page, "studentB");
    await expect(page).toHaveURL(/\/student\/dashboard$/);
    await expect(page.getByText(credentials.studentB.email)).toBeVisible();
  });

  test("shows the assigned disposable session", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "studentB");
    await navTo(page, "My exams");
    await expect(
      page.locator(`a[href="/student/exams/${disposableSessionId}"]`).first()
    ).toBeVisible();
  });

  test("does not show Student A session", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "studentB");
    await navTo(page, "My exams");
    await expect(
      page.locator(`a[href="/student/exams/${manifest.sessionAId}"]`)
    ).not.toBeVisible();
  });

  test("opens session detail", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "studentB");
    await navTo(page, "My exams");
    await page.locator(`a[href="/student/exams/${disposableSessionId}"]`).first().click();
    await expect(page).toHaveURL(new RegExp(`/student/exams/${disposableSessionId}$`));
  });

  test("Student B cannot retrieve Student A session", async ({ request, credentials }) => {
    const tokenB = await apiLogin(request, credentials.studentB.email, credentials.studentB.password);
    const res = await request.get(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${manifest.sessionAId}`,
      { headers: authHeaders(tokenB) }
    );
    expect([403, 404]).toContain(res.status());
  });
});

test.describe.serial("Student B join workflow", () => {
  test("joins the session and persists joined state", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "studentB");
    await navTo(page, "My exams");
    await page.locator(`a[href="/student/exams/${disposableSessionId}"]`).first().click();
    await expect(page.getByRole("button", { name: "Join exam session" })).toBeVisible();
    await page.getByRole("button", { name: "Join exam session" }).click();
    await expect(page.getByText("Joined exam session.").first()).toBeVisible();
    await expect(page.getByRole("button", { name: "Submit exam session" })).toBeVisible();
    await page.reload();
    await expect(page).toHaveURL(new RegExp(`/student/exams/${disposableSessionId}$`));
  });

  test("duplicate join is idempotent", async ({ request, credentials }) => {
    const tokenB = await apiLogin(request, credentials.studentB.email, credentials.studentB.password);
    const res = await request.post(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${disposableSessionId}/join`,
      { headers: authHeaders(tokenB) }
    );
    expect(res.ok()).toBeTruthy();
    const json = await res.json();
    expect(json.join_status).toBe("joined");
  });
});

test.describe.serial("Student B monitoring workflow", () => {
  test("starts monitoring and shows persisted state", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "studentB");
    await navTo(page, "My exams");
    await page.locator(`a[href="/student/exams/${disposableSessionId}"]`).first().click();
    const acknowledge = page.getByRole("checkbox", { name: /acknowledge/i });
    if (!(await acknowledge.isChecked())) {
      await expect(acknowledge).toBeEnabled();
      await acknowledge.click();
    }
    const stopButton = page.getByRole("button", { name: /Stop monitoring/i });
    let startedHere = false;
    if (!(await stopButton.isVisible())) {
      const startButton = page.getByRole("button", { name: /Start monitoring/i });
      await expect(startButton).toBeEnabled();
      await startButton.click();
      startedHere = true;
    }
    if (startedHere) {
      await expect(page.getByText("Monitoring session ready.").first()).toBeVisible();
    }
    await expect(page.getByText("Monitoring status", { exact: true })).toBeVisible();
    await expect(page.getByText("Camera check", { exact: true })).toBeVisible();
    await expect(page.getByText("Monitoring service", { exact: true })).toBeVisible();
    await expect(page.getByText("Monitoring state", { exact: true })).toBeVisible();
  });

  test("captures monitoring session id", async ({ request, credentials }) => {
    const tokenB = await apiLogin(request, credentials.studentB.email, credentials.studentB.password);
    const res = await request.get("http://127.0.0.1:8000/api/v1/me/monitoring-sessions", {
      headers: authHeaders(tokenB),
    });
    if (!res.ok()) throw new Error(`list monitoring failed: ${res.status()}`);
    const json = await res.json();
    const items = json.items ?? json;
    const latest = items[items.length - 1];
    studentBMonitoringId = latest.id;
    writeState({ studentBMonitoringId });
    expect(studentBMonitoringId).toBeTruthy();
  });
});

test.describe.serial("Student B monitoring stop workflow", () => {
  async function ensureMonitoringActive(page: Page) {
    const stopButton = page.getByRole("button", { name: /Stop monitoring/i });
    const startButton = page.getByRole("button", { name: /Start monitoring/i });
    // Wait for the monitoring card and its state queries to finish loading.
    await expect(
      page
        .getByRole("button", {
          name: /Stop monitoring|Start monitoring|Refresh monitoring/i,
        })
        .first()
    ).toBeVisible();
    if (!(await stopButton.isVisible())) {
      await expect(startButton).toBeEnabled();
      await startButton.click();
    }
    await expect(stopButton).toBeVisible();
  }

  test("cancels stop without changing state", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "studentB");
    await navTo(page, "My exams");
    await page.locator(`a[href="/student/exams/${disposableSessionId}"]`).first().click();
    await ensureMonitoringActive(page);
    await page.getByRole("button", { name: /Stop monitoring/i }).click();
    await page.getByRole("button", { name: "Cancel" }).click();
    await expect(page.getByRole("button", { name: /Stop monitoring/i })).toBeVisible();
  });

  test("stops monitoring and persists state", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "studentB");
    await navTo(page, "My exams");
    await page.locator(`a[href="/student/exams/${disposableSessionId}"]`).first().click();
    await ensureMonitoringActive(page);
    await page.getByRole("button", { name: /Stop monitoring/i }).click();
    await page.getByRole("button", { name: "Stop monitoring" }).click();
    await expect(page.getByText("Monitoring stopped.").first()).toBeVisible();
    await page.reload();
    await expect(page).toHaveURL(new RegExp(`/student/exams/${disposableSessionId}$`));
  });
});

test.describe.serial("Student B submit workflow", () => {
  test("submits the session and persists submitted state", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "studentB");
    await navTo(page, "My exams");
    await page.locator(`a[href="/student/exams/${disposableSessionId}"]`).first().click();
    // The student already joined in the earlier workflow step.
    await expect(page.getByRole("button", { name: "Submit exam session" })).toBeVisible();
    await page.getByRole("button", { name: "Submit exam session" }).click();
    await expect(page.getByText("Exam session submitted.").first()).toBeVisible();
    await expect(page.getByText("Submitted", { exact: true }).first()).toBeVisible();
    await page.reload();
    await expect(page).toHaveURL(new RegExp(`/student/exams/${disposableSessionId}$`));
  });
});

test.describe.serial("Student B history and profile", () => {
  test("history shows the submitted session", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "studentB");
    await navTo(page, "History");
    await expect(
      page.locator(`a[href="/student/exams/${disposableSessionId}"]`).first()
    ).toBeVisible();
  });

  test("profile shows read-only identity and no edit controls", async ({ page, loginAsRole, credentials }) => {
    await loginAsRole(page, "studentB");
    await navTo(page, "Profile");
    await expect(page.getByText(credentials.studentB.email)).toBeVisible();
    await expect(page.getByRole("button", { name: /password/i })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /edit/i })).toHaveCount(0);
  });
});

test.describe.serial("Cross-role student privacy", () => {
  test("students cannot access protected or foreign resources", async ({ request, credentials }) => {
    const tokenA = await apiLogin(request, credentials.studentA.email, credentials.studentA.password);
    const tokenB = await apiLogin(request, credentials.studentB.email, credentials.studentB.password);

    let res = await request.get(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${disposableSessionId}`,
      { headers: authHeaders(tokenA) }
    );
    expect([403, 404]).toContain(res.status());

    res = await request.get(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${manifest.sessionAId}`,
      { headers: authHeaders(tokenB) }
    );
    expect([403, 404]).toContain(res.status());

    res = await request.get("http://127.0.0.1:8000/api/v1/users", {
      headers: authHeaders(tokenA),
    });
    expect([403, 404]).toContain(res.status());

    res = await request.post(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${studentBMonitoringId}/reviews`,
      {
        data: { decision: "no_issue" },
        headers: authHeaders(tokenA),
      }
    );
    expect([403, 404]).toContain(res.status());

    res = await request.get("http://127.0.0.1:8000/api/v1/exams", {
      headers: authHeaders(tokenA),
    });
    expect([403, 404]).toContain(res.status());

    // student B monitoring session not accessible by student A
    const msRes = await request.get(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${studentBMonitoringId}`,
      { headers: authHeaders(tokenA) }
    );
    expect([403, 404]).toContain(msRes.status());

    // unauthenticated
    res = await request.get("http://127.0.0.1:8000/api/v1/exam-sessions");
    expect([401, 403]).toContain(res.status());
  });
});
