import { execFileSync } from "node:child_process";
import path from "node:path";
import { expect, test } from "./fixtures/auth.fixture";
import { loadManifest } from "./fixtures/data.fixture";
import {
  ResourceTracker,
  uniqueTestId,
} from "./fixtures/cleanup.fixture";
import type {
  Page,
  APIRequestContext,
} from "@playwright/test";
import type { Credentials } from "./fixtures/auth.fixture";

test.use({ trace: "off", screenshot: "off" });

const manifest = loadManifest();
const backendDir = path.resolve(process.cwd(), "..", "backend");
const pythonBin = path.resolve(backendDir, ".venv", "bin", "python");
const fileResources = new ResourceTracker(`monitoring-spec-${uniqueTestId("run")}`);

test.afterAll(async () => {
  await fileResources.cleanup();
});

const API = "http://127.0.0.1:8000/api/v1";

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

function authHeaders(token: string) {
  return { Authorization: `Bearer ${token}` };
}

let studentAMonitoringId = "";
let studentAExamSessionId = "";
let studentBMonitoringId = "";

async function createMonitoringContext(
  request: APIRequestContext,
  admin: Credentials,
  options: {
    label: string;
    student: Credentials;
    studentId: string;
    supervisorId: string;
    withEvents: boolean;
  }
): Promise<{ monitoringSessionId: string; examSessionId: string }> {
  const adminToken = await apiLogin(request, admin.email, admin.password);
  const studentToken = await apiLogin(
    request,
    options.student.email,
    options.student.password
  );
  const now = Date.now();
  const start = new Date(now - 30 * 60 * 1000).toISOString();
  const end = new Date(now + 2 * 60 * 60 * 1000).toISOString();

  const examRes = await request.post(`${API}/exams`, {
    data: {
      title: `E2E Monitoring Exam ${options.label} ${uniqueTestId("mon")}`,
      description: "Disposable monitoring authorization exam",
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

  const publishRes = await request.patch(`${API}/exams/${exam.id}`, {
    data: { status: "published" },
    headers: authHeaders(adminToken),
  });
  expect(publishRes.ok()).toBeTruthy();

  const sessionRes = await request.post(`${API}/exam-sessions`, {
    data: {
      exam_id: exam.id,
      scheduled_start: start,
      scheduled_end: end,
    },
    headers: authHeaders(adminToken),
  });
  if (!sessionRes.ok()) {
    throw new Error(`session create failed: ${sessionRes.status()} ${await sessionRes.text()}`);
  }
  const examSession = await sessionRes.json();
  fileResources.track({
    type: "exam_session",
    id: examSession.id,
    exam_id: exam.id,
  });

  const participantRes = await request.post(
    `${API}/exam-sessions/${examSession.id}/participants`,
    {
      data: { student_id: options.studentId },
      headers: authHeaders(adminToken),
    }
  );
  if (!participantRes.ok()) {
    throw new Error(`participant assign failed: ${participantRes.status()} ${await participantRes.text()}`);
  }
  const participant = await participantRes.json();
  fileResources.track({
    type: "participant",
    id: participant.id,
    exam_session_id: examSession.id,
    student_id: options.studentId,
  });

  const supervisorRes = await request.post(
    `${API}/exam-sessions/${examSession.id}/supervisors`,
    {
      data: { supervisor_id: options.supervisorId },
      headers: authHeaders(adminToken),
    }
  );
  if (!supervisorRes.ok()) {
    throw new Error(`supervisor assign failed: ${supervisorRes.status()} ${await supervisorRes.text()}`);
  }

  const startRes = await request.post(`${API}/exam-sessions/${examSession.id}/start`, {
    headers: authHeaders(adminToken),
  });
  if (!startRes.ok()) {
    throw new Error(`session start failed: ${startRes.status()} ${await startRes.text()}`);
  }

  const joinRes = await request.post(`${API}/exam-sessions/${examSession.id}/join`, {
    headers: authHeaders(studentToken),
  });
  if (!joinRes.ok()) {
    throw new Error(`join failed: ${joinRes.status()} ${await joinRes.text()}`);
  }

  const ackRes = await request.post(
    `${API}/exam-sessions/${examSession.id}/monitoring-notice-acknowledgement`,
    {
      data: { notice_version: "1" },
      headers: authHeaders(studentToken),
    }
  );
  if (!ackRes.ok()) {
    throw new Error(`ack failed: ${ackRes.status()} ${await ackRes.text()}`);
  }

  const monitoringRes = await request.post(
    `${API}/exam-sessions/${examSession.id}/monitoring-session`,
    { headers: authHeaders(studentToken) }
  );
  if (!monitoringRes.ok()) {
    throw new Error(`start monitoring failed: ${monitoringRes.status()} ${await monitoringRes.text()}`);
  }
  const monitoringJson = await monitoringRes.json();
  const monitoringSessionId =
    monitoringJson.monitoring_session?.id ??
    monitoringJson.id ??
    monitoringJson.monitoring_session_id;
  expect(monitoringSessionId).toBeTruthy();
  fileResources.track({
    type: "monitoring_session_artifacts",
    monitoring_session_id: monitoringSessionId,
    participant_id: participant.id,
  });
  fileResources.track({
    type: "monitoring_session",
    id: monitoringSessionId,
    participant_id: participant.id,
  });

  if (options.withEvents) {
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
  }

  return { monitoringSessionId, examSessionId: examSession.id };
}

test.describe.serial("Monitoring authorization setup", () => {
  test("creates disposable monitoring sessions", async ({ request, credentials }) => {
    const a = await createMonitoringContext(request, credentials.admin, {
      label: "a",
      student: credentials.studentA,
      studentId: manifest.studentAUserId,
      supervisorId: manifest.supervisorAUserId,
      withEvents: true,
    });
    studentAMonitoringId = a.monitoringSessionId;
    studentAExamSessionId = a.examSessionId;
    expect(studentAMonitoringId).toBeTruthy();

    const b = await createMonitoringContext(request, credentials.admin, {
      label: "b",
      student: credentials.studentB,
      studentId: manifest.studentBUserId,
      supervisorId: manifest.supervisorBUserId,
      withEvents: false,
    });
    studentBMonitoringId = b.monitoringSessionId;
    expect(studentBMonitoringId).toBeTruthy();
  });
});

test.describe.serial("Unauthenticated monitoring access", () => {
  test("rejects unauthenticated monitoring detail, events, reviews, and frame upload", async ({
    request,
  }) => {
    expect(studentAMonitoringId).toBeTruthy();
    let res = await request.get(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${studentAMonitoringId}`
    );
    expect([401, 403]).toContain(res.status());

    res = await request.get(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${studentAMonitoringId}/events`
    );
    expect([401, 403]).toContain(res.status());

    res = await request.get(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${studentAMonitoringId}/reviews`
    );
    expect([401, 403]).toContain(res.status());

    res = await request.post(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${studentAMonitoringId}/frame`,
      {
        multipart: {
          frame: {
            name: "frame.jpg",
            mimeType: "image/jpeg",
            buffer: Buffer.from([0xff, 0xd8, 0xff, 0xe0]),
          },
        },
      }
    );
    expect([401, 403]).toContain(res.status());
  });
});

test.describe.serial("Administrator monitoring access", () => {
  test("administrator can read Student A monitoring detail, events, and reviews", async ({
    request,
    credentials,
  }) => {
    const token = await apiLogin(
      request,
      credentials.admin.email,
      credentials.admin.password
    );
    let res = await request.get(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${studentAMonitoringId}`,
      { headers: authHeaders(token) }
    );
    expect(res.status()).toBe(200);
    const detail = await res.json();
    expect(detail.id).toBe(studentAMonitoringId);

    res = await request.get(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${studentAMonitoringId}/events`,
      { headers: authHeaders(token) }
    );
    expect(res.status()).toBe(200);

    res = await request.get(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${studentAMonitoringId}/reviews`,
      { headers: authHeaders(token) }
    );
    expect(res.status()).toBe(200);
  });
});

test.describe.serial("Supervisor cross-ownership monitoring access", () => {
  test("Supervisor B is rejected from Supervisor A monitoring resources", async ({
    request,
    credentials,
  }) => {
    const tokenB = await apiLogin(
      request,
      credentials.supervisorB.email,
      credentials.supervisorB.password
    );
    let res = await request.get(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${studentAMonitoringId}`,
      { headers: authHeaders(tokenB) }
    );
    expect([403, 404]).toContain(res.status());

    res = await request.get(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${studentAMonitoringId}/events`,
      { headers: authHeaders(tokenB) }
    );
    expect([403, 404]).toContain(res.status());

    res = await request.get(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${studentAMonitoringId}/reviews`,
      { headers: authHeaders(tokenB) }
    );
    expect([403, 404]).toContain(res.status());
  });

  test("Supervisor A can read own monitoring events and reviews", async ({
    request,
    credentials,
  }) => {
    const tokenA = await apiLogin(
      request,
      credentials.supervisorA.email,
      credentials.supervisorA.password
    );
    let res = await request.get(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${studentAMonitoringId}/events`,
      { headers: authHeaders(tokenA) }
    );
    expect(res.status()).toBe(200);

    res = await request.get(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${studentAMonitoringId}/reviews`,
      { headers: authHeaders(tokenA) }
    );
    expect(res.status()).toBe(200);

    res = await request.get(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${studentAMonitoringId}`,
      { headers: authHeaders(tokenA) }
    );
    expect(res.status()).toBe(200);
  });
});

test.describe.serial("Student monitoring authorization", () => {
  test("Student B can access own monitoring session", async ({
    request,
    credentials,
  }) => {
    const tokenB = await apiLogin(
      request,
      credentials.studentB.email,
      credentials.studentB.password
    );
    const res = await request.get(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${studentBMonitoringId}`,
      { headers: authHeaders(tokenB) }
    );
    expect(res.status()).toBe(200);
    const detail = await res.json();
    expect(detail.id).toBe(studentBMonitoringId);
  });

  test("Student B cannot read Student A monitoring events or reviews", async ({
    request,
    credentials,
  }) => {
    const tokenB = await apiLogin(
      request,
      credentials.studentB.email,
      credentials.studentB.password
    );
    let res = await request.get(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${studentAMonitoringId}/events`,
      { headers: authHeaders(tokenB) }
    );
    expect([403, 404]).toContain(res.status());

    res = await request.get(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${studentAMonitoringId}/reviews`,
      { headers: authHeaders(tokenB) }
    );
    expect([403, 404]).toContain(res.status());
  });

  test("Student B cannot access Student A monitoring detail", async ({
    request,
    credentials,
  }) => {
    const tokenB = await apiLogin(
      request,
      credentials.studentB.email,
      credentials.studentB.password
    );
    const res = await request.get(
      `http://127.0.0.1:8000/api/v1/monitoring-sessions/${studentAMonitoringId}`,
      { headers: authHeaders(tokenB) }
    );
    expect([403, 404]).toContain(res.status());
  });
});

test.describe.serial("Event type filter", () => {
  test("supervisor can filter and reset events by type", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "supervisorA");
    await navTo(page, "Event review");

    await page.locator("#events-exam-session").click();
    await page
      .getByRole("option", {
        name: new RegExp(studentAExamSessionId.slice(0, 8)),
      })
      .click();

    await page.locator("#events-monitoring-session").click();
    await page
      .getByRole("option", { name: new RegExp(studentAMonitoringId.slice(0, 8)) })
      .click();

    await expect(page.locator("#event-type-filter")).toBeVisible();

    await page.locator("#event-type-filter").click();
    await page.getByRole("option", { name: /No face detected/i }).click();

    await expect(
      page.getByText("E2E synthetic observation: no face detected").first()
    ).toBeVisible();
    await expect(
      page.getByText("E2E synthetic observation: multiple faces")
    ).toHaveCount(0);

    await page.locator("#event-type-filter").click();
    await page.getByRole("option", { name: /All event types/i }).click();

    await expect(
      page.getByText("E2E synthetic observation: multiple faces").first()
    ).toBeVisible();
  });
});
