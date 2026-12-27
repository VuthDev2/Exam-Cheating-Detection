import { spawnSync } from "node:child_process";
import path from "node:path";
import {
  cleanupStaleRunState,
  clearWorkflowState,
} from "./fixtures/cleanup.fixture";

function verifyE2eEnvironment(): void {
  const backendDir = path.resolve(process.cwd(), "..", "backend");
  const pythonBin = path.resolve(backendDir, ".venv", "bin", "python");
  const result = spawnSync(
    pythonBin,
    ["tests/e2e_seed.py", "--verify"],
    {
      cwd: backendDir,
      encoding: "utf8",
      env: {
        ...process.env,
        PYTHONPATH: path.resolve(backendDir, "tests"),
      },
    }
  );
  if (result.status !== 0) {
    const detail = (result.stderr || result.stdout || "").trim();
    throw new Error(
      "E2E preflight failed. The dedicated E2E database identity or manifest " +
        "is not valid. Back up the test manifest, run " +
        "backend/.venv/bin/python tests/e2e_seed.py --apply, then rerun " +
        "Playwright. Do not run against a shared or production database.\n" +
        detail
    );
  }
}

export default async function globalSetup(): Promise<void> {
  // Fail fast before any test if the DB identity or seeded manifest is stale.
  verifyE2eEnvironment();
  // Clean exact test-owned records left by a previous interrupted run.
  cleanupStaleRunState();
  clearWorkflowState();
}
