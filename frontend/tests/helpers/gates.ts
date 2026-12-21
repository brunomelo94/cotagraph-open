import { expect, type Page } from "@playwright/test";
import { seriousA11yViolations } from "./a11y";
import { graphLabelOverlaps } from "./graph-labels";
import { layoutIssues } from "./layout-lint";

export async function expectGates(page: Page, opts: { graph?: boolean } = {}) {
  const a11y = await seriousA11yViolations(page);
  expect(a11y, `axe:\n${JSON.stringify(a11y, null, 2)}`).toEqual([]);
  const layout = await layoutIssues(page);
  expect(layout, `layout:\n${JSON.stringify(layout, null, 2)}`).toEqual([]);
  if (opts.graph) {
    const overlaps = await graphLabelOverlaps(page);
    expect(overlaps, `graph labels:\n${overlaps.join("\n")}`).toEqual([]);
  }
}
