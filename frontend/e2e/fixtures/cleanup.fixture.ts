import { spawnSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";

export type OwnedResource =
  | { type: "user"; id: string; email: string }
  | { type: "exam"; id: string; created_by: string }
  | { type: "exam_session"; id: string; exam_id: string }
  | {
      type: "participant";
      id: string;
      exam_session_id: string;
      student_id: string;
    }
  | { type: "monitoring_session"; id: string; participant_id: string }
  | {
      type: "monitoring_session_artifacts";
      monitoring_session_id: string;
      participant_id: string;
    };

type StateEntry = {
  trackerId: string;
  resource: OwnedResource;
};

const backendDir = path.resolve(process.cwd(), "..", "backend");
const pythonBin = path.resolve(backendDir, ".venv", "bin", "python");
const helperPath = path.resolve(backendDir, "tests", "e2e_cleanup.py");
const runStatePath = path.resolve(process.cwd(), "e2e", ".e2e-run-state.json");
const workflowStatePath = path.resolve(
  process.cwd(),
  "e2e",
  ".e2e-workflow-state.json"
);

export function uniqueTestId(prefix: string): string {
  return `${prefix}-${Date.now()}-${crypto.randomBytes(4).toString("hex")}`;
}

function readState(): StateEntry[] {
  try {
    const raw = fs.readFileSync(runStatePath, "utf8");
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (entry) =>
        entry &&
        typeof entry.trackerId === "string" &&
        entry.resource &&
        typeof entry.resource.type === "string"
    );
  } catch {
    return [];
  }
}

function writeState(entries: StateEntry[]): void {
  if (entries.length === 0) {
    try {
      if (fs.existsSync(runStatePath)) fs.unlinkSync(runStatePath);
    } catch {
      // Ignore local state removal failures.
    }
    return;
  }
  fs.mkdirSync(path.dirname(runStatePath), { recursive: true });
  fs.writeFileSync(runStatePath, JSON.stringify(entries, null, 2), "utf8");
}

export function runCleanupHelper(resources: OwnedResource[]): {
  deleted: number;
  skipped: number;
} {
  if (resources.length === 0) return { deleted: 0, skipped: 0 };
  const result = spawnSync(pythonBin, [helperPath], {
    cwd: backendDir,
    env: {
      ...process.env,
      PYTHONPATH: path.resolve(backendDir, "tests"),
    },
    input: JSON.stringify({ resources }),
    encoding: "utf8",
  });
  if (result.status !== 0) {
    throw new Error(
      `E2E cleanup failed (exit ${result.status}): ${
        result.stderr || result.stdout
      }`
    );
  }
  try {
    return JSON.parse(result.stdout.trim());
  } catch {
    return { deleted: 0, skipped: 0 };
  }
}

export class ResourceTracker {
  private trackerId: string;
  private resources: OwnedResource[] = [];
  private cleaned = false;

  constructor(trackerId: string) {
    this.trackerId = trackerId;
  }

  track(resource: OwnedResource): void {
    this.resources.push(resource);
    const entries = readState();
    entries.push({ trackerId: this.trackerId, resource });
    writeState(entries);
  }

  async cleanup(): Promise<void> {
    if (this.cleaned) return;
    this.cleaned = true;
    if (this.resources.length === 0) {
      this.removeFromState();
      return;
    }
    runCleanupHelper(this.resources);
    this.removeFromState();
  }

  private removeFromState(): void {
    const entries = readState().filter(
      (entry) => entry.trackerId !== this.trackerId
    );
    writeState(entries);
  }
}

export function cleanupStaleRunState(): void {
  const entries = readState();
  if (entries.length === 0) {
    writeState([]);
    return;
  }
  runCleanupHelper(entries.map((entry) => entry.resource));
  writeState([]);
}

export function cleanupAllRunState(): void {
  cleanupStaleRunState();
}

export function readWorkflowState(): Record<string, string> {
  try {
    const parsed = JSON.parse(fs.readFileSync(workflowStatePath, "utf8"));
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      return {};
    }
    return parsed as Record<string, string>;
  } catch {
    return {};
  }
}

export function writeWorkflowState(patch: Record<string, string>): void {
  const merged = { ...readWorkflowState(), ...patch };
  fs.mkdirSync(path.dirname(workflowStatePath), { recursive: true });
  fs.writeFileSync(workflowStatePath, JSON.stringify(merged, null, 2), "utf8");
}

export function clearWorkflowState(): void {
  try {
    if (fs.existsSync(workflowStatePath)) fs.unlinkSync(workflowStatePath);
  } catch {
    // Ignore local state removal failures.
  }
}
