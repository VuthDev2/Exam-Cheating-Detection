import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RetentionManagement } from "@/features/retention/retention-management";
import { jsonResponse, renderWithQuery } from "@/test/query";
import type { RetentionDryRunReport, RetentionPolicy } from "@/types";

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

function makePolicy(overrides: Partial<RetentionPolicy> = {}): RetentionPolicy {
  return {
    id: "policy-1",
    record_category: "operational_monitoring",
    retention_duration_days: 30,
    policy_version: "v1",
    approval_status: "draft",
    effective_date: null,
    approving_authority: null,
    legal_hold_supported: false,
    active: false,
    created_by: "admin-1",
    created_at: "2026-12-01T10:00:00Z",
    updated_at: "2026-12-01T10:00:00Z",
    ...overrides,
  };
}

describe("RetentionManagement", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("lists policies and approves a draft with a duration", async () => {
    let policies = [
      makePolicy(),
      makePolicy({
        id: "policy-2",
        record_category: "access_audit",
        policy_version: "v2",
        retention_duration_days: null,
      }),
    ];
    const approveCalls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/retention-policies/policy-1/approve")) {
          approveCalls.push(url);
          policies = policies.map((policy) =>
            policy.id === "policy-1"
              ? { ...policy, approval_status: "approved" as const }
              : policy
          );
          return jsonResponse(policies[0]);
        }
        return jsonResponse(policies);
      })
    );
    const user = userEvent.setup();

    renderWithQuery(<RetentionManagement />);

    expect(await screen.findByText("Operational monitoring")).toBeInTheDocument();
    expect(screen.getByText("Access audit")).toBeInTheDocument();
    expect(screen.getByText("No duration set")).toBeInTheDocument();

    const approveButtons = screen.getAllByRole("button", { name: "Approve" });
    expect(approveButtons[0]).toBeEnabled();
    expect(approveButtons[1]).toBeDisabled();

    await user.click(approveButtons[0]);
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Approve" }));

    await waitFor(() => {
      expect(approveCalls).toHaveLength(1);
    });
  });

  it("shows dry-run counts and states that no records are deleted", async () => {
    const report: RetentionDryRunReport = {
      evaluation_id: "eval-1",
      evaluated_at: "2026-12-29T10:00:00Z",
      policy_id: "policy-1",
      policy_version: "v1",
      record_category: "operational_monitoring",
      retention_duration_days: 30,
      effective_date: "2026-12-01T10:00:00Z",
      candidate_count: 3,
      excluded_count: 1,
      blocked_count: 0,
      unsupported: false,
      legal_hold_status: "not_supported",
      eligibility_rules: "Ended monitoring sessions older than the cutoff.",
      candidate_ids: ["s1", "s2", "s3"],
      dependent_counts: { monitoring_events: 7 },
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/retention-policies/evaluate")) {
          return jsonResponse([report]);
        }
        return jsonResponse([makePolicy()]);
      })
    );
    const user = userEvent.setup();

    renderWithQuery(<RetentionManagement />);

    expect(
      await screen.findByText("Policies do not delete records")
    ).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: "Run dry-run check" })
    );

    expect(await screen.findByText("3")).toBeInTheDocument();
    expect(screen.getByText("1")).toBeInTheDocument();
    expect(screen.getByText(/7 monitoring events/)).toBeInTheDocument();
    expect(screen.getByText("Not supported")).toBeInTheDocument();
  });
});
