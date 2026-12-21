import { test, expect } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.goto("/__ds");
});

test("BarList renders long Portuguese labels as text, linked, without overlap", async ({ page }) => {
  const g = page.locator('[data-gallery="data"]');
  const row = g.getByRole("link", { name: /Manutenção de escritório de apoio à atividade parlamentar/ });
  await expect(row).toBeVisible();
  const boxes = await g.locator("[data-barlist-label]").evaluateAll((els) =>
    els.map((e) => e.getBoundingClientRect()).map((r) => ({ top: r.top, bottom: r.bottom }))
  );
  for (let i = 1; i < boxes.length; i++) expect(boxes[i].top).toBeGreaterThanOrEqual(boxes[i - 1].bottom - 0.5);
});

test("DataTable aligns money right and formats CNPJ", async ({ page }) => {
  const g = page.locator('[data-gallery="data"]');
  const table = g.getByRole("table", { name: "Fornecedores de exemplo" });
  await expect(table.getByText("00.254.564/0001-50")).toBeVisible();
  const align = await table.locator("td[data-kind=money]").first().evaluate((e) => getComputedStyle(e).textAlign);
  expect(align).toBe("right");
  const region = g.getByRole("region", { name: "Fornecedores de exemplo" });
  await region.focus();
  await expect(region).toBeFocused();
});

test("ChartCard switches to the accessible table", async ({ page }) => {
  const g = page.locator('[data-gallery="data"]');
  await g.getByRole("tab", { name: "Tabela" }).click();
  await expect(g.getByRole("table", { name: "Emendas por ano" })).toBeVisible();
});

test("YearSelect is labelled", async ({ page }) => {
  await expect(page.getByRole("combobox", { name: "Ano" })).toBeVisible();
});
