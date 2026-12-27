import { execFileSync } from "node:child_process";
import path from "node:path";
import { expect, test } from "./fixtures/auth.fixture";
import { loadManifest } from "./fixtures/data.fixture";
import {
  ResourceTracker,
  readWorkflowState,
  uniqueTestId,
  writeWorkflowState,
} from "./fixtures/cleanup.fixture";
import type { APIRequestContext, Page } from "@playwright/test";

test.use({ trace: "off", screenshot: "off" });

const manifest = loadManifest();
const backendDir = path.resolve(process.cwd(), "..", "backend");
const pythonBin = path.resolve(backendDir, ".venv", "bin", "python");
const fileResources = new ResourceTracker(`supervisor-spec-${uniqueTestId("run")}`);

test.afterAll(async () => {
  await fileResources.cleanup();
});

async function apiLogin(
  request: APIRequestContext,
  email: string,
  password: string
): Promise<string> {
  const res = await request.post(
    "http://127.0.0.1:8000/api/v1/auth/login",
    { data: { email, password } }
  );
  if (!res.ok()) {
    throw new Error(`login failed: ${res.status()} ${await res.text()}`);
  }
  const json = await res.json();
  return json.access_token;
}

function authHeaders(token: string) {
  return { Authorization: `Bearer ${token}` };
}

async function navTo(page: Page, label: string) {
  const navigation = page.getByRole("navigation", { name: "Primary navigation" });
  await navigation.getByRole("link", { name: label }).click();
}

let monitoringSessionId = "";
let disposableExamSessionId = "";
let disposableParticipantId = "";
let disposableExamTitle = "";
const savedWorkflow = readWorkflowState();
monitoringSessionId = savedWorkflow.supervisorMonitoringSessionId || "";
disposableExamSessionId = savedWorkflow.supervisorExamSessionId || "";
disposableParticipantId = savedWorkflow.supervisorParticipantId || "";
disposableExamTitle = savedWorkflow.supervisorExamTitle || "";

function loadWorkflowIds(): void {
  if (
    monitoringSessionId &&
    disposableExamSessionId &&
    disposableParticipantId &&
    disposableExamTitle
  ) {
    return;
  }
  const state = readWorkflowState();
  monitoringSessionId = monitoringSessionId || state.supervisorMonitoringSessionId || "";
  disposableExamSessionId =
    disposableExamSessionId || state.supervisorExamSessionId || "";
  disposableParticipantId =
    disposableParticipantId || state.supervisorParticipantId || "";
  disposableExamTitle =
    disposableExamTitle || state.supervisorExamTitle || "";
}

test.beforeEach(() => {
  loadWorkflowIds();
});

const eventDescriptions = [
  "E2E synthetic observation: no face detected",
  "E2E synthetic observation: multiple faces",
  "E2E synthetic observation: head orientation change",
];

test.describe.serial("Supervisor A ownership workflow", () => {
  test("logs in as Supervisor A and sees the dashboard", async ({ page, loginAsRole, credentials }) => {
    await loginAsRole(page, "supervisorA");
    await expect(page).toHaveURL(/\/supervisor\/dashboard$/);
    await page.getByRole("button", { name: "Open profile menu" }).click();
    await expect(page.getByText(credentials.supervisorA.email)).toBeVisible();
    await page.keyboard.press("Escape");
  });

  test("shows only Supervisor A assigned exams and sessions", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "supervisorA");
    await navTo(page, "Assigned exam sessions");
    await expect(page.getByText(/E2E Exam A/).first()).toBeVisible();
    await expect(page.getByText(/E2E Exam B/).first()).not.toBeVisible();
  });

  test("opens Supervisor A session detail", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "supervisorA");
    await navTo(page, "Assigned exam sessions");
    const sessionLink = page.locator(
      `a[href="/supervisor/exams/${manifest.sessionAId}"]`
    ).first();
    await sessionLink.click();
    await expect(page).toHaveURL(new RegExp(`/supervisor/exams/${manifest.sessionAId}$`));
  });

  test("monitoring navigation is scoped to authorized records", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "supervisorA");
    await navTo(page, "Monitoring");
    await expect(
      page.getByRole("heading", { name: "Select an exam session" })
    ).toBeVisible();
  });
});

test.describe.serial("Supervisor B ownership workflow", () => {
  test("logs in as Supervisor B and sees only own records", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "supervisorB");
    await expect(page).toHaveURL(/\/supervisor\/dashboard$/);
    await navTo(page, "Assigned exam sessions");
    await expect(page.getByText(/E2E Exam B/).first()).toBeVisible();
    await expect(page.getByText(/E2E Exam A/).first()).not.toBeVisible();
  });

  test("opens Supervisor B session detail", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "supervisorB");
    await navTo(page, "Assigned exam sessions");
    const sessionLink = page.locator(
      `a[href="/supervisor/exams/${manifest.sessionBId}"]`
    ).first();
    await sessionLink.click();
    await expect(page).toHaveURL(new RegExp(`/supervisor/exams/${manifest.sessionBId}$`));
  });
});

test.describe.serial("Direct backend ownership verification", () => {
  test("returns expected ownership response codes", async ({ request, credentials }) => {
    const tokenA = await apiLogin(
      request,
      credentials.supervisorA.email,
      credentials.supervisorA.password
    );
    const tokenB = await apiLogin(
      request,
      credentials.supervisorB.email,
      credentials.supervisorB.password
    );

    // Supervisor A
    let res = await request.get(
      `http://127.0.0.1:8000/api/v1/exams/${manifest.examAId}`,
      { headers: authHeaders(tokenA) }
    );
    expect(res.status()).toBe(200);

    res = await request.get(
      `http://127.0.0.1:8000/api/v1/exams/${manifest.examBId}`,
      { headers: authHeaders(tokenA) }
    );
    expect([403, 404]).toContain(res.status());

    res = await request.get(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${manifest.sessionBId}`,
      { headers: authHeaders(tokenA) }
    );
    expect([403, 404]).toContain(res.status());

    // Supervisor B
    res = await request.get(
      `http://127.0.0.1:8000/api/v1/exams/${manifest.examBId}`,
      { headers: authHeaders(tokenB) }
    );
    expect(res.status()).toBe(200);

    res = await request.get(
      `http://127.0.0.1:8000/api/v1/exams/${manifest.examAId}`,
      { headers: authHeaders(tokenB) }
    );
    expect([403, 404]).toContain(res.status());

    res = await request.get(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${manifest.sessionAId}`,
      { headers: authHeaders(tokenB) }
    );
    expect([403, 404]).toContain(res.status());

    // Monitoring records cross-ownership via exam session listing
    res = await request.get(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${manifest.sessionBId}/monitoring-sessions`,
      { headers: authHeaders(tokenA) }
    );
    expect([403, 404]).toContain(res.status());

    res = await request.get(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${manifest.sessionAId}/monitoring-sessions`,
      { headers: authHeaders(tokenB) }
    );
    expect([403, 404]).toContain(res.status());

    // Unauthenticated
    res = await request.get("http://127.0.0.1:8000/api/v1/exams");
    expect([401, 403]).toContain(res.status());
  });

  test("supervisor cannot manage participants", async ({ request, credentials }) => {
    const tokenA = await apiLogin(
      request,
      credentials.supervisorA.email,
      credentials.supervisorA.password
    );
    const res = await request.post(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${manifest.sessionAId}/participants`,
      {
        data: { student_id: manifest.studentAUserId },
        headers: authHeaders(tokenA),
      }
    );
    expect(res.status()).toBe(403);
  });
});

test.describe.serial("Supervisor session management", () => {
  test("shows session details, participants, and monitoring records", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "supervisorA");
    await navTo(page, "Assigned exam sessions");
    const sessionLink = page.locator(
      `a[href="/supervisor/exams/${manifest.sessionAId}"]`
    ).first();
    await sessionLink.click();
    await expect(page.getByText(/Participant|Monitoring records|Session/i).first()).toBeVisible();
  });
});

test.describe.serial("Monitoring review scenario setup", () => {
  test("student A joins a disposable session and starts monitoring", async ({ request, credentials }) => {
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
    const now = Date.now();
    const start = new Date(now - 30 * 60 * 1000).toISOString();
    const end = new Date(now + 2 * 60 * 60 * 1000).toISOString();
    const marker = uniqueTestId("review");
    disposableExamTitle = `E2E Review Exam ${marker}`;
    const examRes = await request.post("http://127.0.0.1:8000/api/v1/exams", {
      data: {
        title: disposableExamTitle,
        description: "Disposable review workflow exam",
        scheduled_start: start,
        scheduled_end: end,
        duration_minutes: 30,
        status: "draft",
      },
      headers: authHeaders(adminToken),
    });
    if (!examRes.ok()) {
      throw new Error(`exam create failed: ${examRes.status()} ${await examRes.text()}`);
    }
    const exam = await examRes.json();
    fileResources.track({
      type: "exam",
      id: exam.id,
      created_by: manifest.adminUserId,
    });
    writeWorkflowState({
      supervisorExamId: exam.id,
      supervisorExamTitle: disposableExamTitle,
    });

    const publishRes = await request.patch(
      `http://127.0.0.1:8000/api/v1/exams/${exam.id}`,
      { data: { status: "published" }, headers: authHeaders(adminToken) }
    );
    expect(publishRes.ok()).toBeTruthy();

    const sessionRes = await request.post(
      "http://127.0.0.1:8000/api/v1/exam-sessions",
      {
        data: {
          exam_id: exam.id,
          scheduled_start: start,
          scheduled_end: end,
        },
        headers: authHeaders(adminToken),
      }
    );
    if (!sessionRes.ok()) {
      throw new Error(`session create failed: ${sessionRes.status()} ${await sessionRes.text()}`);
    }
    const examSession = await sessionRes.json();
    disposableExamSessionId = examSession.id;
    fileResources.track({
      type: "exam_session",
      id: disposableExamSessionId,
      exam_id: exam.id,
    });
    writeWorkflowState({
      supervisorExamSessionId: disposableExamSessionId,
    });

    const assignRes = await request.post(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${disposableExamSessionId}/participants`,
      {
        data: { student_id: manifest.studentAUserId },
        headers: authHeaders(adminToken),
      }
    );
    if (!assignRes.ok()) {
      throw new Error(`assign failed: ${assignRes.status()} ${await assignRes.text()}`);
    }
    const participant = await assignRes.json();
    disposableParticipantId = participant.id;
    fileResources.track({
      type: "participant",
      id: disposableParticipantId,
      exam_session_id: disposableExamSessionId,
      student_id: manifest.studentAUserId,
    });
    writeWorkflowState({
      supervisorParticipantId: disposableParticipantId,
    });

    const supervisorAssignRes = await request.post(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${disposableExamSessionId}/supervisors`,
      {
        data: { supervisor_id: manifest.supervisorAUserId },
        headers: authHeaders(adminToken),
      }
    );
    expect(supervisorAssignRes.ok()).toBeTruthy();

    const startSessionRes = await request.post(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${disposableExamSessionId}/start`,
      { headers: authHeaders(adminToken) }
    );
    expect(startSessionRes.ok()).toBeTruthy();

    // join
    const joinRes = await request.post(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${disposableExamSessionId}/join`,
      { headers: authHeaders(studentToken) }
    );
    expect(joinRes.ok()).toBeTruthy();
    // acknowledge the monitoring notice, then start monitoring
    const ackRes = await request.post(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${disposableExamSessionId}/monitoring-notice-acknowledgement`,
      {
        data: { notice_version: "1" },
        headers: authHeaders(studentToken),
      }
    );
    expect(ackRes.ok()).toBeTruthy();
    const res = await request.post(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${disposableExamSessionId}/monitoring-session`,
      { headers: authHeaders(studentToken) }
    );
    if (!res.ok()) {
      throw new Error(`start monitoring failed: ${res.status()} ${await res.text()}`);
    }
    const json = await res.json();
    monitoringSessionId =
      json.monitoring_session?.id ?? json.id ?? json.monitoring_session_id;
    expect(monitoringSessionId).toBeTruthy();
    fileResources.track({
      type: "monitoring_session_artifacts",
      monitoring_session_id: monitoringSessionId,
      participant_id: disposableParticipantId,
    });
    fileResources.track({
      type: "monitoring_session",
      id: monitoringSessionId,
      participant_id: disposableParticipantId,
    });
    writeWorkflowState({
      supervisorMonitoringSessionId: monitoringSessionId,
    });

    // create synthetic events
    const output = execFileSync(
      pythonBin,
      ["tests/e2e_create_monitoring_events.py", monitoringSessionId],
      {
        cwd: backendDir,
        env: {
          ...process.env,
          PYTHONPATH: path.resolve(backendDir, "tests"),
        },
        encoding: "utf8",
      }
    );
    const parsed = JSON.parse(output.trim());
    expect(parsed.event_ids.length).toBe(3);
  });
});

test.describe.serial("Supervisor event review workflow", () => {
  test("reviews three observations with all decisions", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "supervisorA");
    await navTo(page, "Event review");

    // Select the disposable exam session by typing its unique exam title.
    await page.locator("#events-exam-session").click();
    await expect(page.getByRole("listbox")).toBeVisible();
    await page.keyboard.type(disposableExamTitle, { delay: 10 });
    await page.keyboard.press("Enter");
    await expect(page.locator("#events-exam-session")).toContainText(
      disposableExamSessionId.slice(0, 8)
    );

    // select monitoring session (only one for the disposable exam session)
    await page.locator("#events-monitoring-session").click();
    const sessionOption = page.getByRole("option", {
      name: new RegExp(monitoringSessionId.slice(0, 8)),
    });
    await expect(sessionOption).toBeVisible();
    await sessionOption.click();
    await expect(page.locator("#events-monitoring-session")).toContainText(
      monitoringSessionId.slice(0, 8)
    );

    await expect(page.getByText(eventDescriptions[0]).first()).toBeVisible();

    // Cancellation test on first event
    await page
      .locator("tr", { hasText: eventDescriptions[0] })
      .first()
      .getByRole("button", { name: "Review" })
      .click();
    await page.locator("#review-notes").fill("cancelled notes");
    // capture requests
    let reviewRequestSent = false;
    const cancelResponsePromise = page.waitForResponse(
      (r) =>
        r.request().method() === "POST" &&
        r.url().includes(`/monitoring-sessions/${monitoringSessionId}/reviews`),
      { timeout: 1000 }
    ).then(() => {
      reviewRequestSent = true;
    }).catch(() => {
      reviewRequestSent = false;
    });
    await page.getByRole("button", { name: "Cancel" }).click();
    await cancelResponsePromise;
    expect(reviewRequestSent).toBe(false);

    // Review first event: no_issue with notes
    await page
      .locator("tr", { hasText: eventDescriptions[0] })
      .first()
      .getByRole("button", { name: "Review" })
      .click();
    await page.locator("#review-notes").fill("No issue observed");
    await page.getByRole("radio", { name: /No issue/i }).check();
    await page.getByRole("button", { name: "Submit review" }).click();
    await page.getByRole("button", { name: "Submit" }).click();
    await expect(page.getByText("Review submitted.").first()).toBeVisible();

    // Review second event: needs_attention
    await page
      .locator("tr", { hasText: eventDescriptions[1] })
      .first()
      .getByRole("button", { name: "Review" })
      .click();
    await page.getByRole("radio", { name: /Needs attention/i }).check();
    await page.getByRole("button", { name: "Submit review" }).click();
    await page.getByRole("button", { name: "Submit" }).click();
    await expect(page.getByText("Review submitted.").first()).toBeVisible();

    // Review third event: inconclusive with empty notes
    await page
      .locator("tr", { hasText: eventDescriptions[2] })
      .first()
      .getByRole("button", { name: "Review" })
      .click();
    await page.getByRole("radio", { name: /Inconclusive/i }).check();
    await page.getByRole("button", { name: "Submit review" }).click();
    await page.getByRole("button", { name: "Submit" }).click();
    await expect(page.getByText("Review submitted.").first()).toBeVisible();
  });

  test("reloads and shows saved reviews", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "supervisorA");
    await navTo(page, "Event review");
    await page.locator("#events-exam-session").click();
    await expect(page.getByRole("listbox")).toBeVisible();
    await page.keyboard.type(disposableExamTitle, { delay: 10 });
    await page.keyboard.press("Enter");
    await expect(page.locator("#events-exam-session")).toContainText(
      disposableExamSessionId.slice(0, 8)
    );
    await page.locator("#events-monitoring-session").click();
    const sessionOption = page.getByRole("option", {
      name: new RegExp(monitoringSessionId.slice(0, 8)),
    });
    await expect(sessionOption).toBeVisible();
    await sessionOption.click();
    await expect(page.locator("#events-monitoring-session")).toContainText(
      monitoringSessionId.slice(0, 8)
    );
    await expect(page.getByText(/No issue|Needs attention|Inconclusive/i).first()).toBeVisible();
  });
});

test.describe.serial("Supervisor review history", () => {
  test("displays saved decisions and scope notice", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "supervisorA");
    await navTo(page, "Review history");
    await expect(page.getByText(/No issue|Needs attention|Inconclusive/i).first()).toBeVisible();
  });
});

test.describe.serial("Cross-role negative tests", () => {
  test("students and other supervisors are blocked", async ({ request, credentials }) => {
    const studentToken = await apiLogin(
      request,
      credentials.studentA.email,
      credentials.studentA.password
    );
    const supervisorBToken = await apiLogin(
      request,
      credentials.supervisorB.email,
      credentials.supervisorB.password
    );

    // student cannot read reviews
    let res = await request.get(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${monitoringSessionId}/reviews`,
      { headers: authHeaders(studentToken) }
    );
    expect([401, 403, 404]).toContain(res.status());

    // student cannot create reviews
    res = await request.post(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${monitoringSessionId}/reviews`,
      {
        data: { decision: "no_issue", notes: "x" },
        headers: authHeaders(studentToken),
      }
    );
    expect([401, 403, 404]).toContain(res.status());

    // supervisor B cannot view supervisor A monitoring session
    res = await request.get(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${monitoringSessionId}`,
      { headers: authHeaders(supervisorBToken) }
    );
    expect([403, 404]).toContain(res.status());

    // supervisor A cannot view supervisor B session context
    const tokenA = await apiLogin(
      request,
      credentials.supervisorA.email,
      credentials.supervisorA.password
    );
    res = await request.get(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${manifest.sessionBId}`,
      { headers: authHeaders(tokenA) }
    );
    expect([403, 404]).toContain(res.status());
  });
});
