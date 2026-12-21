import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";

export async function seriousA11yViolations(page: Page) {
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  return result.violations
    .filter((v) => v.impact === "serious" || v.impact === "critical")
    .map((v) => ({
      id: v.id,
      impact: String(v.impact),
      targets: v.nodes.slice(0, 5).map((n) => n.target.join(" ")),
    }));
}
