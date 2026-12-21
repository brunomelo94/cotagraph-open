import { test, expect } from "@playwright/test";
import { expectGates } from "../helpers/gates";
import { readSource } from "../helpers/source";

test("deputy profile passes gates", async ({ page }) => {
  await page.goto("/deputies/69871");
  await expect(page.getByRole("heading", { level: 1, name: /Bacelar/i })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Cota parlamentar por categoria" })).toBeVisible();
  await page.waitForLoadState("networkidle");
  await expectGates(page);
});

test("the net-of-refunds caption shows only where the data is net (v2), never under legacy", async ({ page, request }) => {
  // Legacy drops every vlrLiquido <= 0 row, so refunds are not netted there: the caption would be false.
  const source = await readSource(request);
  await page.goto("/deputies/69871");
  await expect(page.getByRole("heading", { name: "Cota parlamentar por categoria" })).toBeVisible();
  const caption = page.getByText("Valores líquidos: estornos e reembolsos já descontados.");
  if (source === "v2") await expect(caption).toBeVisible();
  else await expect(caption).toHaveCount(0);
});

test("CEAP suppliers tab passes gates and formats CNPJ", async ({ page }) => {
  await page.goto("/deputies/69871");
  await page.getByRole("tab", { name: "Fornecedores" }).click();
  await expect(page.getByText("00.254.564/0001-50")).toBeVisible();
  await expect(page.locator('a[href^="/companies/"]').first()).toBeVisible();
  await expectGates(page);
});

test("nonexistent deputy shows not-found with recovery links", async ({ page }) => {
  await page.goto("/deputies/99999999");
  await expect(page.getByRole("heading", { level: 1, name: "Parlamentar não encontrado" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Ver todos os parlamentares" })).toBeVisible();
  await expectGates(page);
});

test("out-of-range ids are not-found pages, not errors", async ({ page }) => {
  // > int32: the API answers 422; the page must still say "not found", never a retry loop.
  for (const path of ["/deputies/99999999999", "/people/99999999999", "/people/0"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1, name: "Parlamentar não encontrado" })).toBeVisible();
  }
});

test("the deputy URL resolves to the canonical person page under v2 (CC-1)", async ({ page, request }) => {
  test.skip((await readSource(request)) !== "v2", "v2 only: legacy has no person pages");
  await page.goto("/deputies/69871");
  await expect(page).toHaveURL(/\/people\/\d+$/);
  await expect(page.getByRole("heading", { level: 1, name: /Bacelar/i })).toBeVisible();
  await expect(page.getByText(/Ficha · Deputado\(a\) federal/)).toBeVisible();
});

test("amendment year dropdown, chart, and tile derive the latest year from loaded data", async ({ page, request }) => {
  // The latest year is whatever the loaded rows hold (the page derives it from the same first 200 rows),
  // never a constant: loading a newer year must not turn this gate red.
  const body = await (await request.get("/api/v1/deputies/69871/amendments?limit=200")).json();
  const years: number[] = [...new Set<number>(body.items.map((i: { year: number }) => i.year))];
  expect(years.length).toBeGreaterThan(0);
  const latest = String(Math.max(...years));

  await page.goto("/deputies/69871");
  await page.waitForLoadState("networkidle");

  // 1. "Ano mais recente" tile shows the latest loaded year
  const latestYearTile = page
    .locator("div.border")
    .filter({ has: page.getByText("Ano mais recente", { exact: true }) });
  await expect(latestYearTile).toBeVisible();
  await expect(latestYearTile.getByText(latest)).toBeVisible();

  // 2. "Emendas por ano" chart card displays the latest year
  const chartCard = page.locator("section", {
    has: page.getByRole("heading", { name: "Emendas por ano" }),
  });
  await expect(chartCard).toBeVisible();
  await chartCard.getByRole("tab", { name: "Tabela" }).click();
  await expect(chartCard.locator("table").getByRole("cell", { name: latest })).toBeVisible();

  // 3. YearSelect dropdown offers the latest year and filters amendments table
  const selectTrigger = page.getByRole("combobox", { name: "Ano das emendas" });
  await expect(selectTrigger).toBeVisible();
  await expect(selectTrigger).toHaveText("Todos os anos");

  await selectTrigger.click();
  const optionLatest = page.getByRole("option", { name: latest });
  await expect(optionLatest).toBeVisible();
  await optionLatest.click();
  await expect(selectTrigger).toHaveText(latest);

  // Filtered table shows the latest year's amendments
  const amendmentsSection = page.locator("section", {
    has: page.getByRole("heading", { name: "Emendas", exact: true }),
  });
  await expect(amendmentsSection.locator("table").getByRole("cell", { name: latest }).first()).toBeVisible();

  // Reset to "Todos os anos"
  await selectTrigger.click();
  await page.getByRole("option", { name: "Todos os anos" }).click();
  await expect(selectTrigger).toHaveText("Todos os anos");

  await expectGates(page);
});

test("deputy with zero amendments displays placeholder tile and handles empty years", async ({ page }) => {
  await page.goto("/deputies/227660");
  await page.waitForLoadState("networkidle");

  const latestYearTile = page
    .locator("div.border")
    .filter({ has: page.getByText("Ano mais recente", { exact: true }) });
  await expect(latestYearTile).toBeVisible();
  await expect(latestYearTile.getByText("—")).toBeVisible();

  await expect(page.getByRole("heading", { name: "Emendas por ano" })).toHaveCount(0);

  const selectTrigger = page.getByRole("combobox", { name: "Ano das emendas" });
  await expect(selectTrigger).toBeVisible();
  await expect(selectTrigger).toHaveText("Todos os anos");

  await selectTrigger.click();
  await expect(page.getByRole("option", { name: "Todos os anos" })).toBeVisible();
  await expect(page.getByRole("option", { name: "2025" })).toHaveCount(0);
  await page.keyboard.press("Escape");

  await expectGates(page);
});

test("peer distribution beeswarm renders house benchmarks, toggles, dot tap and passes gates", async ({ page, request }) => {
  test.skip((await readSource(request)) !== "v2", "v2 only: peer distribution needs the v2 read model");
  await page.goto("/deputies/69871");
  const card = page.getByTestId("peer-beeswarm-card");
  await expect(card).toBeVisible();
  await expect(card.getByTestId("peer-summary-copy")).toContainText("percentil");
  await expect(card.getByTestId("peer-summary-copy")).toContainText("Câmara dos Deputados");
  await expect(card.getByTestId("peer-beeswarm-svg")).toBeVisible();

  await card.getByRole("button", { name: "Cota parlamentar" }).click();
  await expect(card.getByTestId("peer-summary-copy")).toContainText("percentil");

  await card.getByRole("button", { name: "Todos na Casa" }).click();
  await expect(card.getByTestId("peer-summary-copy")).toContainText("parlamentares cadastrados");

  await card.getByTestId("peer-beeswarm-svg").locator('g[role="button"]').first().click();
  await expect(card.getByTestId("peer-dot-inspector")).toContainText("R$");

  await card.getByRole("tab", { name: "Tabela" }).click();
  await expect(card.getByRole("table").getByRole("cell", { name: "Mediana (P50)" })).toBeVisible();
  await card.getByRole("tab", { name: "Gráfico" }).click();

  await expectGates(page);
});
