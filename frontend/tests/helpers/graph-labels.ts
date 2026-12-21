import type { Page } from "@playwright/test";

/** Pairs of visible Cytoscape node labels whose rendered boxes intersect. Needs window.__cy (?e2e=1). */
export async function graphLabelOverlaps(page: Page): Promise<string[]> {
  await page.waitForFunction(() => (window as unknown as { __cy?: unknown }).__cy !== undefined);
  return page.evaluate(() => {
    type BB = { x1: number; x2: number; y1: number; y2: number };
    type N = { id(): string; style(k: string): string; renderedBoundingBox(o: object): BB; visible(): boolean };
    const cy = (window as unknown as { __cy: { nodes(): { toArray(): N[] } } }).__cy;
    const labelled = cy.nodes().toArray().filter(
      (n) => n.visible() && n.style("label") !== "" && Number(n.style("text-opacity")) > 0
    );
    const boxes = labelled.map((n) => ({
      id: n.id(),
      bb: n.renderedBoundingBox({ includeNodes: false, includeEdges: false, includeLabels: true }),
    }));
    const out: string[] = [];
    for (let i = 0; i < boxes.length; i++) {
      for (let j = i + 1; j < boxes.length; j++) {
        const a = boxes[i].bb, b = boxes[j].bb;
        if (a.x1 < b.x2 && b.x1 < a.x2 && a.y1 < b.y2 && b.y1 < a.y2) out.push(`${boxes[i].id} ∩ ${boxes[j].id}`);
      }
    }
    return out;
  });
}
