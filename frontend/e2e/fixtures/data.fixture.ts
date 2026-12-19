import fs from "node:fs";
import path from "node:path";

type Manifest = {
  runId: string;
  adminUserId: string;
  supervisorAUserId: string;
  supervisorBUserId: string;
  studentAUserId: string;
  studentBUserId: string;
  disabledStudentUserId?: string;
  examAId: string;
  examBId: string;
  sessionAId: string;
  sessionBId: string;
  participantAId: string;
  participantBId: string;
};

const ACCOUNTS_PATH =
  process.env.E2E_ACCOUNTS_FILE ||
  path.resolve(process.cwd(), "..", "backend", ".env.e2e.accounts");

function parseEnvFile(filePath: string): Record<string, string> {
  if (!fs.existsSync(filePath)) return {};
  const values: Record<string, string> = {};
  for (const rawLine of fs.readFileSync(filePath, "utf8").split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith("#") || !line.includes("=")) continue;
    const [key, ...rest] = line.split("=");
    values[key.trim()] = rest.join("=").trim();
  }
  return values;
}

export function loadManifest(): Manifest {
  const values = parseEnvFile(ACCOUNTS_PATH);
  const runId = values.E2E_RUN_ID || "";
  if (!runId) {
    throw new Error("E2E_RUN_ID is missing from account file");
  }
  return {
    runId,
    adminUserId: values.E2E_ADMIN_USER_ID || "",
    supervisorAUserId: values.E2E_SUPERVISOR_A_USER_ID || "",
    supervisorBUserId: values.E2E_SUPERVISOR_B_USER_ID || "",
    studentAUserId: values.E2E_STUDENT_A_USER_ID || "",
    studentBUserId: values.E2E_STUDENT_B_USER_ID || "",
    disabledStudentUserId: values.E2E_DISABLED_STUDENT_USER_ID,
    examAId: values.E2E_EXAM_A_ID || "",
    examBId: values.E2E_EXAM_B_ID || "",
    sessionAId: values.E2E_SESSION_A_ID || "",
    sessionBId: values.E2E_SESSION_B_ID || "",
    participantAId: values.E2E_PARTICIPANT_A_ID || "",
    participantBId: values.E2E_PARTICIPANT_B_ID || "",
  };
}

export type { Manifest };
