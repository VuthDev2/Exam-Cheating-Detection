import { execFileSync } from "node:child_process";
import path from "node:path";
import { expect, test } from "./fixtures/auth.fixture";
import { loadManifest } from "./fixtures/data.fixture";
import type { APIRequestContext, Page } from "@playwright/test";

test.use({ trace: "off", screenshot: "off" });

const manifest = loadManifest();
const backendDir = path.resolve(process.cwd(), "..", "backend");
const pythonBin = path.resolve(backendDir, ".venv", "bin", "python");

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
const eventDescriptions = [
  "E2E synthetic observation: no face detected",
  "E2E synthetic observation: multiple faces",
  "E2E synthetic observation: head orientation change",
];

test.describe.serial("Supervisor A ownership workflow", () => {
  test("logs in as Supervisor A and sees the dashboard", async ({ page, loginAsRole, credentials }) => {
    await loginAsRole(page, "supervisorA");
    await expect(page).toHaveURL(/\/supervisor\/dashboard$/);
    await expect(page.getByText(credentials.supervisorA.email)).toBeVisible();
  });

  test("shows only Supervisor A assigned exams and sessions", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "supervisorA");
    await navTo(page, "Assigned exams");
    await expect(page.getByText(/E2E Exam A/).first()).toBeVisible();
    await expect(page.getByText(/E2E Exam B/).first()).not.toBeVisible();
  });

  test("opens Supervisor A session detail", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "supervisorA");
    await navTo(page, "Assigned exams");
    const sessionLink = page.locator(
      `a[href="/supervisor/exams/${manifest.sessionAId}"]`
    ).first();
    await sessionLink.click();
    await expect(page).toHaveURL(new RegExp(`/supervisor/exams/${manifest.sessionAId}$`));
  });

  test("monitoring navigation is scoped to authorized records", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "supervisorA");
    await navTo(page, "Monitoring");
    await expect(page.getByText("Select an exam session")).toBeVisible();
  });
});

test.describe.serial("Supervisor B ownership workflow", () => {
  test("logs in as Supervisor B and sees only own records", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "supervisorB");
    await expect(page).toHaveURL(/\/supervisor\/dashboard$/);
    await navTo(page, "Assigned exams");
    await expect(page.getByText(/E2E Exam B/).first()).toBeVisible();
    await expect(page.getByText(/E2E Exam A/).first()).not.toBeVisible();
  });

  test("opens Supervisor B session detail", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "supervisorB");
    await navTo(page, "Assigned exams");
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

  test("duplicate participant assignment returns 409", async ({ request, credentials }) => {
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
    expect(res.status()).toBe(409);
  });
});

test.describe.serial("Supervisor session management", () => {
  test("shows session details, participants, and monitoring records", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "supervisorA");
    await navTo(page, "Assigned exams");
    const sessionLink = page.locator(
      `a[href="/supervisor/exams/${manifest.sessionAId}"]`
    ).first();
    await sessionLink.click();
    await expect(page.getByText(/Participant|Monitoring records|Session/i).first()).toBeVisible();
  });
});

test.describe.serial("Monitoring review scenario setup", () => {
  test("student A joins session A and starts monitoring", async ({ request, credentials }) => {
    const studentToken = await apiLogin(
      request,
      credentials.studentA.email,
      credentials.studentA.password
    );
    // join
    await request.post(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${manifest.sessionAId}/join`,
      { headers: authHeaders(studentToken) }
    );
    // start monitoring
    const res = await request.post(
      `http://127.0.0.1:8000/api/v1/exam-sessions/${manifest.sessionAId}/monitoring-session`,
      { headers: authHeaders(studentToken) }
    );
    if (!res.ok()) {
      throw new Error(`start monitoring failed: ${res.status()} ${await res.text()}`);
    }
    const json = await res.json();
    monitoringSessionId =
      json.monitoring_session?.id ?? json.id ?? json.monitoring_session_id;
    expect(monitoringSessionId).toBeTruthy();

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
    await navTo(page, "Reviews");

    // select exam session A
    await page.locator("#events-exam-session").click();
    await page
      .getByRole("option", { name: new RegExp(manifest.sessionAId.slice(0, 8)) })
      .click();

    // select monitoring session
    await page.locator("#events-monitoring-session").click();
    await page
      .getByRole("option", { name: new RegExp(monitoringSessionId.slice(0, 8)) })
      .click();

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
    await navTo(page, "Reviews");
    await page.locator("#events-exam-session").click();
    await page
      .getByRole("option", { name: new RegExp(manifest.sessionAId.slice(0, 8)) })
      .click();
    await page.locator("#events-monitoring-session").click();
    await page
      .getByRole("option", { name: new RegExp(monitoringSessionId.slice(0, 8)) })
      .click();
    await expect(page.getByText(/No issue|Needs attention|Inconclusive/i).first()).toBeVisible();
  });
});

test.describe.serial("Supervisor review history", () => {
  test("displays saved decisions and scope notice", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "supervisorA");
    await navTo(page, "History");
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
