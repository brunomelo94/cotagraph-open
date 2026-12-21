import { test, expect, type Page } from "@playwright/test";
import { expectGates } from "../helpers/gates";
import { PERSON_LINK } from "../helpers/source";

test("company profile passes gates", async ({ page }) => {
  await page.goto("/companies/07319323000191");
  await expect(page.getByRole("heading", { level: 1, name: /PANTANAL/i })).toBeVisible();
  await expect(page.locator(PERSON_LINK).first()).toBeVisible();
  await expect(page.getByText("07.319.323/0001-91")).toBeVisible();
  await expectGates(page);
});

test("nonexistent company shows not-found", async ({ page }) => {
  await page.goto("/companies/99999999000191");
  await expect(page.getByRole("heading", { level: 1, name: "Empresa não encontrada" })).toBeVisible();
  await expectGates(page);
});

test("companies index passes gates", async ({ page }) => {
  await page.goto("/companies");
  await expect(page.getByRole("heading", { level: 1, name: "Empresas" })).toBeVisible();
  await expectGates(page);
});

// --- Receita Federal registry card and QSA (journalism plan B2, ADR-028 §6) ----------------------------------
// The API answers are served by the test, so the sections are proven on any loaded database: the profile,
// the (empty) payers and the partners of a fictional company.

const REGISTRY_CNPJ = "99906001000100";

const PROFILE = {
  supplier_id: 1, entity_id: `beneficiary_${REGISTRY_CNPJ}`, cnpj: REGISTRY_CNPJ, name: "EMPRESA EXEMPLO LTDA",
  kind: "company", uf: "BA", municipality: "SALVADOR", graph_eligible: true, in_graph: false,
  amendment_brl: 1_000_000, quota_brl: 0, quota_camara_brl: 0, quota_senado_brl: 0, ceap_brl: 0, total_brl: 1_000_000,
  payer_count: 1, amendment_payer_count: 1, quota_payer_count: 0, is_shared: false,
  amendment_types: ["bancada"], by_year: [{ year: 2025, amendment_brl: 1_000_000, quota_brl: 0, ceap_brl: 0 }],
};

const REGISTRY = {
  legal_name: "EMPRESA EXEMPLO COMERCIO LTDA", legal_nature_code: "2062", legal_nature: "Sociedade Empresária Limitada",
  share_capital_brl: 150000.5, company_size: "Empresa de pequeno porte", is_headquarters: true,
  registration_status: "Ativa", registration_status_date: "2022-03-14", opening_date: "2022-03-14",
  cnae_main_code: "4711302", cnae_main: "Comércio varejista de mercadorias em geral", cnae_secondary_codes: ["4712100"],
  uf: "BA", municipality: "SALVADOR", snapshot: "2026-10",
};

const PARTNERS = {
  total: 3, snapshot: "2026-10",
  items: [
    { kind: "natural_person", name: "MARIA EXEMPLO", document: "***123456**", qualification: "Sócio-Administrador", entry_date: "2022-03-14" },
    { kind: "legal_entity", name: "HOLDING EXEMPLO SA", document: "06535751", qualification: "Sócio", entry_date: "2023-01-02" },
    { kind: "natural_person", name: "JOAO SEM DOCUMENTO", document: null, qualification: "Administrador", entry_date: null },
  ],
};

async function serveCompany(page: Page, opts: { registry: typeof REGISTRY | null; partners?: object }) {
  const requested: string[] = [];
  await page.route(`**/api/v1/companies/${REGISTRY_CNPJ}`, (r) => r.fulfill({ json: { ...PROFILE, registry: opts.registry } }));
  await page.route(`**/api/v1/companies/${REGISTRY_CNPJ}/payers*`, (r) => r.fulfill({ json: { total: 0, items: [] } }));
  await page.route(`**/api/v1/companies/${REGISTRY_CNPJ}/partners*`, (r) => {
    requested.push(r.request().url());
    return r.fulfill({ json: opts.partners ?? PARTNERS });
  });
  return requested;
}

test("a company with a registry shows the Receita Federal card and the QSA as published", async ({ page }) => {
  await serveCompany(page, { registry: REGISTRY });
  await page.goto(`/companies/${REGISTRY_CNPJ}`);
  await expect(page.getByRole("heading", { level: 2, name: "Cadastro na Receita Federal" })).toBeVisible();
  const card = page.locator("#cadastro-receita");
  await expect(card.getByText("14/03/2022").first()).toBeVisible(); // início de atividade
  await expect(card.getByText("R$ 150.000,50")).toBeVisible();
  await expect(card.getByText("Ativa")).toBeVisible();
  await expect(card.getByText("Empresa de pequeno porte")).toBeVisible();
  await expect(card.getByText("4711302 · Comércio varejista de mercadorias em geral")).toBeVisible();
  await expect(card.getByText("Snapshot 10/2026")).toBeVisible();

  await expect(page.getByRole("heading", { level: 2, name: "Quadro societário (QSA)" })).toBeVisible();
  const qsa = page.locator("#qsa");
  await expect(qsa.getByText("MARIA EXEMPLO")).toBeVisible();
  await expect(qsa.getByText("***.123.456-**")).toBeVisible(); // the Receita's own mask, never completed
  await expect(qsa.getByText("06.535.751", { exact: true })).toBeVisible();
  await expect(qsa.getByRole("note")).toContainText("CPF parcialmente ocultado pela Receita Federal");
  await expect(qsa.getByRole("note")).toContainText("Snapshot 10/2026");
  await expectGates(page);
});

test("a company without a registry row shows neither section and does not ask for partners", async ({ page }) => {
  const requested = await serveCompany(page, { registry: null });
  await page.goto(`/companies/${REGISTRY_CNPJ}`);
  await expect(page.getByRole("heading", { level: 1, name: /EMPRESA EXEMPLO/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Cadastro na Receita Federal" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Quadro societário (QSA)" })).toHaveCount(0);
  expect(requested).toEqual([]);
  await expectGates(page);
});

test("a registry without partners says so instead of showing an empty table", async ({ page }) => {
  await serveCompany(page, { registry: REGISTRY, partners: { total: 0, snapshot: null, items: [] } });
  await page.goto(`/companies/${REGISTRY_CNPJ}`);
  await expect(page.getByText("Nenhum sócio consta nos dados carregados do cadastro")).toBeVisible();
  await expect(page.getByRole("table", { name: "Sócios e administradores desta empresa" })).toHaveCount(0);
  await expectGates(page);
});

test("a complete CPF is never rendered, even if the API ever sent one", async ({ page }) => {
  const leaky = { ...PARTNERS, items: [{ ...PARTNERS.items[0], document: "12345678901" }] };
  await serveCompany(page, { registry: REGISTRY, partners: leaky });
  await page.goto(`/companies/${REGISTRY_CNPJ}`);
  await expect(page.locator("#qsa").getByText("MARIA EXEMPLO")).toBeVisible();
  const text = await page.locator("main, body").first().innerText();
  expect(text).not.toMatch(/12345678901|123\.456\.789-01/);
});
