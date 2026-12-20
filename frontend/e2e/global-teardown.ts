import {
  cleanupAllRunState,
  clearWorkflowState,
} from "./fixtures/cleanup.fixture";

export default async function globalTeardown(): Promise<void> {
  // Clean exact test-owned records if a spec file did not finish cleanup.
  cleanupAllRunState();
  clearWorkflowState();
}
