import { expect, test } from "@playwright/test";

test("backend health endpoint responds through the frontend proxy", async ({ page }) => {
  const response = await page.request.get("/api/v1/health");
  expect(response.ok()).toBeTruthy();
  const body = await response.json();
  expect(body).toMatchObject({ status: "ok" });
});

test("backend health endpoint responds directly", async ({ request }) => {
  const response = await request.get("http://127.0.0.1:8000/api/v1/health");
  expect(response.ok()).toBeTruthy();
});

test("no test-only login route exists", async ({ page }) => {
  const response = await page.request.get("/test-login");
  expect(response.status()).toBe(404);
});
