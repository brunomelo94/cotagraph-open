import { test, expect } from "@playwright/test";
import { layoutIssues } from "../helpers/layout-lint";
import { seriousA11yViolations } from "../helpers/a11y";

test("layout lint: clean page has no issues", async ({ page }) => {
  await page.setContent(`<main><h1>Título</h1><p>Texto curto.</p></main>`);
  expect(await layoutIssues(page)).toEqual([]);
});

test("layout lint: detects page overflow", async ({ page }) => {
  await page.setContent(`<div style="width:3000px">largo</div>`);
  expect((await layoutIssues(page)).map((i) => i.kind)).toContain("page-overflow");
});

test("layout lint: detects clipped text but ignores ellipsis and sr-only", async ({ page }) => {
  await page.setContent(`
    <div style="width:60px;overflow:hidden;white-space:nowrap">Todos os estados do Brasil</div>
    <div style="width:60px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis">Reticências intencionais</div>
    <span class="sr-only" style="position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0,0,0,0)">Somente leitor de tela</span>`);
  const kinds = (await layoutIssues(page)).filter((i) => i.kind === "clipped");
  expect(kinds).toHaveLength(1);
  expect(kinds[0].detail).toContain("Todos os estados");
});

test("layout lint: detects overlapping text, including SVG ticks", async ({ page }) => {
  await page.setContent(`
    <div style="position:relative;height:40px">
      <span style="display:inline-block;margin-top:0">PARLAMENTAR.</span>
    </div>
    <div style="margin-top:-34px"><span>LOCAÇÃO OU</span></div>
    <svg width="200" height="60"><text x="10" y="20">ESCRITÓRIO</text><text x="12" y="24">APOIO</text></svg>`);
  const overlaps = (await layoutIssues(page)).filter((i) => i.kind === "overlap");
  expect(overlaps.length).toBeGreaterThanOrEqual(2);
});

test("axe: reports unlabeled controls as serious or critical", async ({ page }) => {
  await page.setContent(`<html lang="pt-BR"><body><main><h1>x</h1><button></button></main></body></html>`);
  const ids = (await seriousA11yViolations(page)).map((v) => v.id);
  expect(ids).toContain("button-name");
});
