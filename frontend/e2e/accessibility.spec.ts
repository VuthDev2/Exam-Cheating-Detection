import type { Page } from "@playwright/test";
import { expect, test } from "./fixtures/auth.fixture";

type AxeViolation = {
  id: string;
  impact: string | null;
  description: string;
  nodes: { length: number }[];
};

type AxeWindow = Window & {
  axe?: {
    run: (
      doc: Document,
      options: unknown
    ) => Promise<{ violations: AxeViolation[] }>;
  };
};

async function runAxe(page: Page) {
  await page.addScriptTag({ path: require.resolve("axe-core") });
  return page.evaluate(async () => {
    const axeWindow = window as unknown as AxeWindow;
    const results = await axeWindow.axe!.run(document, {
      runOnly: {
        type: "tag",
        values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"],
      },
    });
    return results.violations.map((v) => ({
      id: v.id,
      impact: v.impact,
      description: v.description,
      nodes: v.nodes.length,
    }));
  });
}

function serious(violations: { impact: string | null }[]) {
  return violations.filter((v) =>
    v.impact === "critical" || v.impact === "serious"
  );
}

test.describe("Automated accessibility (axe-core)", () => {
  test("administrator dashboard has no serious axe violations", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "admin");
    const violations = await runAxe(page);
    console.log("admin dashboard axe violations:", JSON.stringify(violations));
    expect(serious(violations)).toEqual([]);
  });

  test("administrator users page has no serious axe violations", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "admin");
    await page.getByRole("navigation", { name: "Primary navigation" })
      .getByRole("link", { name: "Users" }).click();
    const violations = await runAxe(page);
    console.log("admin users axe violations:", JSON.stringify(violations));
    expect(serious(violations)).toEqual([]);
  });

  test("supervisor dashboard has no serious axe violations", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "supervisorA");
    const violations = await runAxe(page);
    console.log("supervisor dashboard axe violations:", JSON.stringify(violations));
    expect(serious(violations)).toEqual([]);
  });

  test("student dashboard has no serious axe violations", async ({ page, loginAsRole }) => {
    await loginAsRole(page, "studentA");
    const violations = await runAxe(page);
    console.log("student dashboard axe violations:", JSON.stringify(violations));
    expect(serious(violations)).toEqual([]);
  });
});
