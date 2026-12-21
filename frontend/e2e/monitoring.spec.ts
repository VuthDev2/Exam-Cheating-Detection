import { expect, test } from "./fixtures/auth.fixture";
import { loadManifest } from "./fixtures/data.fixture";
import type { Page, APIRequestContext } from "@playwright/test";

test.use({ trace: "off", screenshot: "off" });

const manifest = loadManifest();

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
let studentBMonitoringId = "";

test.describe.serial("Monitoring authorization setup", () => {
  test("discovers protected monitoring session ids", async ({ request, credentials }) => {
    const tokenA = await apiLogin(
      request,
      credentials.studentA.email,
      credentials.studentA.password
    );
    const res = await request.get(
      "http://127.0.0.1:8000/api/v1/me/monitoring-sessions",
      { headers: authHeaders(tokenA) }
    );
    expect(res.ok()).toBeTruthy();
    const json = await res.json();
    const items = json.items ?? json;
    expect(Array.isArray(items)).toBeTruthy();
    expect(items.length).toBeGreaterThan(0);
    studentAMonitoringId = items[0].id;
    expect(studentAMonitoringId).toBeTruthy();

    const tokenB = await apiLogin(
      request,
      credentials.studentB.email,
      credentials.studentB.password
    );
    const resB = await request.get(
      "http://127.0.0.1:8000/api/v1/me/monitoring-sessions",
      { headers: authHeaders(tokenB) }
    );
    expect(resB.ok()).toBeTruthy();
    const jsonB = await resB.json();
    const itemsB = jsonB.items ?? jsonB;
    expect(Array.isArray(itemsB)).toBeTruthy();
    expect(itemsB.length).toBeGreaterThan(0);
    studentBMonitoringId = itemsB[0].id;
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
      .getByRole("option", { name: new RegExp(manifest.sessionAId.slice(0, 8)) })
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
