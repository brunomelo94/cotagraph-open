import { test, expect } from "@playwright/test";
import { clickAndRead } from "./helpers/download";
import { PERSON_LINK, readSource } from "./helpers/source";
import { amendmentCode, indicatorWithRows } from "./helpers/v2-data";

// This suite is pinned to a real record in the ingested dataset: CNPJ
// 07319323000191 ("PANTANAL..."), a company paid by more than one deputy
// (a shared supplier), which is what M2/M4 need to assert on. If a
// re-ingestion drops this CNPJ or it stops being a shared supplier, these
// tests will fail with a bare Playwright timeout/assertion error pointing
// nowhere obvious — when that happens, pick a replacement CNPJ from
// `company_totals` with `payer_count > 1` and update the "07319323000191"
// literal below and the "pantanal" search term in M5 together.

// M5: "I know a company's name — show me everything about it."
test("M5: search a company by name and open its profile", async ({ page }) => {
  await page.goto("/");
  await page.getByPlaceholder(/Buscar parlamentar, empresa ou CNPJ/i).fill("pantanal");
  await page.getByRole("option", { name: /PANTANAL/i }).first().click();
  await expect(page.getByRole("heading", { name: /PANTANAL/i })).toBeVisible();
  await expect(page.getByText(/Total recebido/i)).toBeVisible();
});

// M2: "Which deputies paid this company?" — unreachable before this phase. Payers link to their
// person page (`/people/{id}` under v2, `/deputies/{camara_id}` under legacy).
test("M2: a company profile lists the deputies who paid it", async ({ page }) => {
  await page.goto("/companies/07319323000191");
  await expect(page.getByText(/Pago por \d+ pagadores/i)).toBeVisible();
  // The payers table is a second, independent fetch (fired only after the
  // company profile query resolves, per CompanyDetail.tsx's `enabled: !!cnpj
  // && !!company`) — wait for at least one payer link to render before
  // harvesting hrefs, otherwise evaluateAll races the network and reads an
  // empty table. Same guard as M4 below.
  const payerLinks = page.locator(PERSON_LINK);
  await expect(payerLinks.first()).toBeVisible();
  expect(await payerLinks.count()).toBeGreaterThan(1); // more than one payer == a shared supplier (M4)
});

// M4 as a distinct claim: the same company connects two different deputies.
test("M4: two different deputies reachable from one company", async ({ page }) => {
  await page.goto("/companies/07319323000191");
  // The payers table is a second, independent fetch (fired only after the
  // company profile query resolves) — wait for at least one payer link to
  // render before harvesting hrefs, otherwise evaluateAll races the network
  // and reads an empty table.
  const deputyLinks = page.locator(PERSON_LINK);
  await expect(deputyLinks.first()).toBeVisible();
  const hrefs = await deputyLinks.evaluateAll((els) =>
    els.map((e) => (e as HTMLAnchorElement).href)
  );
  expect(new Set(hrefs).size).toBeGreaterThan(1);
});

// A4 (journalism plan, CC-3 option B): "From a person's amendment to the convênio and the official portal
// link." The person page lists the amendment with its code as a link; the amendment page lists the
// convênio with the Portal da Transparência link, which opens in a new tab and is never fetched here.
test("A4: from a person's amendment to its convênio and the official portal link", async ({ page, request }) => {
  test.skip((await readSource(request)) !== "v2", "v2 only: the amendment page needs the v2 read model");
  const found = await amendmentCode(request, true);
  test.skip(!found, "no amendment with convênios loaded (run make amendments-v2 after migration 015)");

  await page.goto(`/people/${found!.person.person_id}`);
  await page.getByRole("link", { name: found!.code }).first().click();
  await expect(page.getByRole("heading", { level: 1, name: `Emenda ${found!.code}` })).toBeVisible();
  await expect(page.getByRole("heading", { level: 2, name: "Convênios vinculados" })).toBeVisible();

  const portal = page.getByRole("link", { name: /Ver no Portal da Transparência/ }).first();
  await expect(portal).toHaveAttribute("href", /^https:\/\/portaldatransparencia\.gov\.br\/convenios\/\d+$/);
  await expect(portal).toHaveAttribute("target", "_blank");
  await expect(portal).toHaveAttribute("rel", /noopener/);
});

// M6 (journalism plan A7, CC-5): "What stands out statistically?" From the navigation to an indicator, with the
// methodological disclaimer on the page, a filtered table whose rows lead to the supplier, and a CSV of the
// list with the LEIA-ME that carries the same disclaimer. Skips when the loaded data has no indicator rows.
test("M6: from the navigation to an indicator, its disclaimer, a filter and a supplier's page", async ({ page, request }) => {
  test.skip((await readSource(request)) !== "v2", "v2 only: the indicators need the v2 read model");
  const ind = await indicatorWithRows(request, { filter: "legal_nature_group" });
  test.skip(!ind, "no indicator rows loaded (the read model has no indicator rows)");

  await page.goto("/");
  await page.getByRole("navigation", { name: "Principal" }).getByRole("link", { name: "Indicadores" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Indicadores de Concentração e Recorrência" })).toBeVisible();
  await expect(page.getByTestId("methodology-banner")).toContainText("não constitui acusação, indício ou prova de irregularidade");

  await page.getByRole("button", { name: new RegExp(ind!.title.slice(0, 30)) }).click();
  await expect(page.getByRole("heading", { level: 2, name: ind!.title })).toBeVisible();
  await expect(page.getByRole("table", { name: `Indicador: ${ind!.title}` })).toBeVisible();

  // The CSV is a clean table; the disclaimer travels in the LEIA-ME downloaded next to it.
  const csv = await clickAndRead(page, page.getByRole("button", { name: "Baixar CSV (usuários avançados de planilhas)" }));
  expect(csv.text.replace(/^\ufeff/, "").startsWith("Posição;")).toBe(true);
  const readme = await clickAndRead(page, page.getByRole("button", { name: "Baixar LEIA-ME (.txt)" }).first());
  expect(readme.text).toContain("Aviso legal e metodológico");

  const supplier = page.getByRole("table", { name: `Indicador: ${ind!.title}` }).locator('a[href^="/companies/"], a[href^="/suppliers/"]').first();
  await expect(supplier).toBeVisible();
  await supplier.click();
  await expect(page).toHaveURL(/\/(companies|suppliers)\//);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
});

// M3: "Is this parliamentarian's spending typical, low or high compared to peers in the same house?"
test("M3: compare a parliamentarian against same-house peers with median and percentile", async ({ page, request }) => {
  test.skip((await readSource(request)) !== "v2", "v2 only: peer comparison needs the v2 read model");
  await page.goto("/deputies/69871");
  const card = page.getByTestId("peer-beeswarm-card");
  await expect(card).toBeVisible();
  await expect(card.getByTestId("peer-summary-copy")).toContainText(/percentil/);
  await expect(card.getByTestId("peer-summary-copy")).toContainText(/mediana/);
  await expect(card.getByTestId("peer-beeswarm-svg")).toBeVisible();
});
