import {
  cleanupStaleRunState,
  clearWorkflowState,
} from "./fixtures/cleanup.fixture";

export default async function globalSetup(): Promise<void> {
  // Clean exact test-owned records left by a previous interrupted run.
  cleanupStaleRunState();
  clearWorkflowState();
}
