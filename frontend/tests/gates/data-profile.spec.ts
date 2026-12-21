import { test, expect, type Page } from "@playwright/test";
import { expectGates } from "../helpers/gates";
import { readSource } from "../helpers/source";

// Years, types and partial-data copy come from GET /meta/data-profile and from the person's own loaded
// rows, never from constants (P3-4: no hard-coded amendment year anywhere). These tests prove it by
// serving a profile and amendment rows for a year no loader has ever produced (2031).
test.beforeEach(async ({ request }) => {
  test.skip((await readSource(request)) !== "v2", "v2 only: the legacy read source has no data profile");
});

const FUTURE = 2031;

async function serveFutureProfile(page: Page) {
  await page.route("**/api/v1/meta/data-profile", async (route) => {
    const real = await (await route.fetch()).json();
    await route.fulfill({
      json: {
        ...real,
        profile: "pix",
        profiles: ["pix"],
        amendment_types: ["transferencia_especial"],
        amendment_years: [FUTURE],
        amendment_periods: [
          { type: "transferencia_especial", first_month: `${FUTURE}-01-01`, last_month: `${FUTURE}-12-01`, years: [FUTURE] },
        ],
        quota_periods: [{ house: "camara", first_year: FUTURE, last_year: FUTURE, years: [FUTURE] }],
        graph_profile: "free_tier",
        graph_window_years: [FUTURE],
      },
    });
  });
}

test("every year control, the chart and the notes follow the data profile and the person's rows", async ({ page, request }) => {
  const person = await (await request.get("/api/v1/deputies/69871")).json();
  await serveFutureProfile(page);
  const row = {
    amendment_code: "203100000001", amendment_year: FUTURE, type: "transferencia_especial",
    amendment_type: "Emenda Individual - Transferências Especiais", author_id: 1, author_kind: "deputy", house: "camara",
    supplier_id: 1, beneficiary_entity_id: "beneficiary_12345678000199", beneficiary_name: "MUNICIPIO DE EXEMPLO",
    beneficiary_cnpj: "12345678000199", beneficiary_kind: "public_entity", amount_brl: 1_000_000, payment_count: 1, year: FUTURE,
  };
  await page.route(`**/api/v1/people/${person.person_id}/amendments*`, (route) =>
    route.fulfill({
      json: {
        total: 1, total_brl: 1_000_000, items: [row],
        by_year: [{ year: FUTURE, total_brl: 1_000_000, payment_count: 1 }],
        by_type: [{ type: "transferencia_especial", amendment_type: row.amendment_type, total_brl: 1_000_000, payment_count: 1 }],
      },
    }),
  );
  await page.goto(`/people/${person.person_id}`);
  await page.waitForLoadState("networkidle");

  // latest-year tile and chart table
  const tile = page.locator("div.border").filter({ has: page.getByText("Ano mais recente", { exact: true }) });
  await expect(tile.getByText(String(FUTURE))).toBeVisible();
  const chart = page.locator("section", { has: page.getByRole("heading", { name: "Emendas por ano" }) });
  await chart.getByRole("tab", { name: "Tabela" }).click();
  await expect(chart.locator("table").getByRole("cell", { name: String(FUTURE) })).toBeVisible();

  // amendment year filter: the person's own years only (no 2025, no static list)
  await page.getByRole("combobox", { name: "Ano das emendas" }).click();
  await expect(page.getByRole("option", { name: String(FUTURE) })).toBeVisible();
  await expect(page.getByRole("option", { name: "2025" })).toHaveCount(0);
  await page.keyboard.press("Escape");

  // quota year filter: the profile's quota years, not 2022…today
  await page.getByRole("combobox", { name: "Ano da cota parlamentar" }).click();
  await expect(page.getByRole("option", { name: String(FUTURE) })).toBeVisible();
  await expect(page.getByRole("option", { name: "2022" })).toHaveCount(0);
  await page.keyboard.press("Escape");

  // data-profile aware copy: the period, and a partial-data warning for the pix profile
  const note = page.getByTestId("data-profile-note");
  await expect(note).toContainText(`Dados carregados: emendas de ${FUTURE}; cota parlamentar de ${FUTURE}.`);
  await expect(note).toContainText("apenas emendas do tipo: Individual · Transferência especial");
  await expectGates(page);
});

test("the dashboard states which period is loaded", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("data-profile-note")).toContainText(/Dados carregados: emendas de \d{4}/);
});

test("graph copy follows the CC-2 suppliers rule and the active graph profile", async ({ page, request }) => {
  await serveFutureProfile(page);
  const person = await (await request.get("/api/v1/deputies/69871")).json();
  await page.goto(`/graph/person_${person.person_id}?e2e=1`);
  await expect(page.getByRole("heading", { level: 1, name: /Bacelar/i })).toBeVisible();
  await expect(page.getByText(/Não inclui o Banco do Brasil/)).toBeVisible();
  await expect(page.getByText(/Perfil do grafo «free_tier»/)).toBeVisible();
  await expect(page.getByText(`O grafo mostra apenas o ano de ${FUTURE}.`)).toBeVisible();
  await expect(page.getByText("Autor coletivo", { exact: true })).toBeVisible(); // legend
  await expectGates(page, { graph: true });
});

test("graph landing ranks parliamentarians and can include benches and committees", async ({ page }) => {
  await page.goto("/graph");
  await expect(page.getByRole("heading", { level: 1, name: "Escolha um parlamentar para explorar" })).toBeVisible();
  await expect(page.getByRole("link", { name: /Incluir bancadas e comissões/ })).toBeVisible();
  await page.getByRole("link", { name: /Incluir bancadas e comissões/ }).click();
  await expect(page).toHaveURL(/scope=all/);
  await expect(page.getByRole("link", { name: /^(BANCADA|COM\.|RELATOR)/ }).first()).toBeVisible();
  await expectGates(page);
});

test("old shared graph URLs with edge_type=ceap keep working", async ({ page, request }) => {
  const person = await (await request.get("/api/v1/deputies/69871")).json();
  await page.goto(`/graph/deputy_69871?edge_type=ceap&e2e=1`);
  await expect(page.getByRole("heading", { level: 1, name: /Bacelar/i })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Tipo de ligação" })).toHaveText("Cota parlamentar");
  await expect(page.getByRole("alert")).toHaveCount(0);
  expect(person.person_id).toBeGreaterThan(0);
});
