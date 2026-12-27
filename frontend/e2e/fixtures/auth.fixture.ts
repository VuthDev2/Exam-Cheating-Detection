/* eslint-disable react-hooks/rules-of-hooks */
import fs from "node:fs";
import path from "node:path";
import { expect, test as base, type Page } from "@playwright/test";
import { ResourceTracker, uniqueTestId } from "./cleanup.fixture";

type RoleKey =
  | "admin"
  | "supervisorA"
  | "supervisorB"
  | "studentA"
  | "studentB";

type Credentials = {
  email: string;
  password: string;
  fullName?: string;
};

type AccountMap = Record<RoleKey, Credentials>;

const ACCOUNTS_PATH =
  process.env.E2E_ACCOUNTS_FILE ||
  path.resolve(process.cwd(), "..", "backend", ".env.e2e.accounts");

function parseEnvFile(filePath: string): Record<string, string> {
  if (!fs.existsSync(filePath)) {
    return {};
  }
  const values: Record<string, string> = {};
  for (const rawLine of fs.readFileSync(filePath, "utf8").split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith("#") || !line.includes("=")) continue;
    const [key, ...rest] = line.split("=");
    values[key.trim()] = rest.join("=").trim();
  }
  return values;
}

function loadCredentials(): AccountMap {
  const values = parseEnvFile(ACCOUNTS_PATH);
  const adminEmail = values.E2E_ADMIN_EMAIL || "";
  const adminPassword = values.E2E_ADMIN_PASSWORD || "";
  const adminName = values.E2E_ADMIN_FULL_NAME;

  const supervisorAEmail =
    values.E2E_SUPERVISOR_A_EMAIL_ACTUAL ||
    values.E2E_SUPERVISOR_A_EMAIL ||
    "";
  const supervisorBEmail =
    values.E2E_SUPERVISOR_B_EMAIL_ACTUAL ||
    values.E2E_SUPERVISOR_B_EMAIL ||
    "";
  const studentAEmail =
    values.E2E_STUDENT_A_EMAIL_ACTUAL || values.E2E_STUDENT_A_EMAIL || "";
  const studentBEmail =
    values.E2E_STUDENT_B_EMAIL_ACTUAL || values.E2E_STUDENT_B_EMAIL || "";

  return {
    admin: {
      email: adminEmail,
      password: adminPassword,
      fullName: adminName,
    },
    supervisorA: {
      email: supervisorAEmail,
      password: values.E2E_SUPERVISOR_A_PASSWORD || "",
      fullName: values.E2E_SUPERVISOR_A_FULL_NAME,
    },
    supervisorB: {
      email: supervisorBEmail,
      password: values.E2E_SUPERVISOR_B_PASSWORD || "",
      fullName: values.E2E_SUPERVISOR_B_FULL_NAME,
    },
    studentA: {
      email: studentAEmail,
      password: values.E2E_STUDENT_A_PASSWORD || "",
      fullName: values.E2E_STUDENT_A_FULL_NAME,
    },
    studentB: {
      email: studentBEmail,
      password: values.E2E_STUDENT_B_PASSWORD || "",
      fullName: values.E2E_STUDENT_B_FULL_NAME,
    },
  };
}

const ROLE_HOME: Record<RoleKey, string> = {
  admin: "/admin/dashboard",
  supervisorA: "/supervisor/dashboard",
  supervisorB: "/supervisor/dashboard",
  studentA: "/student/dashboard",
  studentB: "/student/dashboard",
};

export async function loginAs(page: Page, role: RoleKey): Promise<void> {
  const creds = loadCredentials()[role];
  // A browser context can already be authenticated from an earlier step.
  // Clear any stored session and reload so the login form is shown and the
  // previous role cannot redirect away from /login.
  await page.goto("/login");
  await page.evaluate(() => window.sessionStorage.clear());
  await page.goto("/login");
  await page.locator("#email").fill(creds.email);
  await page.locator("#password").fill(creds.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL(new RegExp(ROLE_HOME[role].replace("/", "\\/") + "$"));
  await expect(page).toHaveURL(new RegExp(ROLE_HOME[role].replace("/", "\\/") + "$"));
}

export const test = base.extend<{
  credentials: AccountMap;
  loginAsRole: (page: Page, role: RoleKey) => Promise<void>;
  resources: ResourceTracker;
}>({
  credentials: async ({}, use) => {
    await use(loadCredentials());
  },
  loginAsRole: async ({}, use) => {
    await use(async (page: Page, role: RoleKey) => {
      await loginAs(page, role);
    });
  },
  resources: async ({}, use, testInfo) => {
    const tracker = new ResourceTracker(`test-${uniqueTestId(testInfo.testId)}`);
    await use(tracker);
    await tracker.cleanup();
  },
});

export { expect };
export type { RoleKey, Credentials, AccountMap };
