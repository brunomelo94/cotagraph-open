import { test, expect } from "@playwright/test";
import { expectGates } from "../helpers/gates";
import { PHOTO_URL, stubOfficialPhotos, withPhotos } from "../helpers/photos";
import { readSource } from "../helpers/source";
import { amendmentCode } from "../helpers/v2-data";

// The amendment page (`/emendas/:code`, journalism plan A4, ADR-023 §5-§6): its convênios with deep links
// to the official portals, and the code cells that lead to it. The records are found through the API, so
// the flows survive re-ingestion; a stack without convênios skips with the reason. No test ever fetches
// an external URL (the portals answer 405 to non-browser clients): links are asserted as attributes.

test.beforeEach(async ({ request }) => {
  test.skip((await readSource(request)) !== "v2", "v2 only: the amendment endpoint and page need the v2 read model");
});

const GOV_HOSTS = ["portaldatransparencia.gov.br", "discricionarias.transferegov.sistema.gov.br"];

test("an amendment with convênios lists them with portal and TransfereGov links in a new tab", async ({ page, request }) => {
  const found = await amendmentCode(request, true);
  test.skip(!found, "no amendment with convênios loaded (run make amendments-v2 after migration 015)");
  await page.goto(`/emendas/${found!.code}`);

  await expect(page.getByRole("heading", { level: 1, name: `Emenda ${found!.code}` })).toBeVisible();
  const table = page.getByRole("table", { name: "Convênios vinculados à emenda" });
  await expect(table).toBeVisible();
  await expect(page.getByRole("columnheader", { name: /Valor do convênio \(valor pactuado, não é pagamento\)/ })).toBeVisible();
  await expect(page.getByText("Ver no Portal da Transparência").first()).toBeVisible();
  await expect(page.getByText("Ver no TransfereGov").first()).toBeVisible();

  // Every external link: https, an official host, a new tab that cannot reach back (rel), announced as such.
  const external = page.locator('a[target="_blank"]');
  expect(await external.count()).toBeGreaterThan(0);
  const attrs = await external.evaluateAll((els) =>
    els.map((e) => ({
      href: (e as HTMLAnchorElement).href,
      rel: e.getAttribute("rel") ?? "",
      hint: e.textContent ?? "",
    })),
  );
  for (const a of attrs) {
    const url = new URL(a.href);
    expect(url.protocol, a.href).toBe("https:");
    expect(GOV_HOSTS, a.href).toContain(url.hostname);
    expect(a.rel.split(/\s+/), a.href).toEqual(expect.arrayContaining(["noopener", "noreferrer"]));
    expect(a.hint, a.href).toContain("abre em nova aba");
  }
  // No link on the page leaves the app for any other host.
  const hosts = await page.locator("a[href^='http']").evaluateAll((els) => els.map((e) => new URL((e as HTMLAnchorElement).href).hostname));
  for (const h of hosts) expect(GOV_HOSTS).toContain(h);

  await page.waitForLoadState("networkidle");
  await expectGates(page);
});

test("an amendment without convênios says so and still links to its official page", async ({ page, request }) => {
  const found = await amendmentCode(request, false);
  test.skip(!found, "every loaded amendment has convênios");
  await page.goto(`/emendas/${found!.code}`);
  await expect(page.getByRole("heading", { level: 1, name: `Emenda ${found!.code}` })).toBeVisible();
  await expect(
    page.getByText("Nenhum convênio vinculado a esta emenda (emendas Pix e transferências fundo a fundo não usam convênio)."),
  ).toBeVisible();
  await expect(page.getByRole("table", { name: "Convênios vinculados à emenda" })).toHaveCount(0);
  await page.waitForLoadState("networkidle");
  await expectGates(page);
});

test("the amendment's author links to their page and shows the official photo of a parliamentarian", async ({ page, request }) => {
  const found = (await amendmentCode(request, false)) ?? (await amendmentCode(request, true));
  test.skip(!found, "no amendment loaded");
  await stubOfficialPhotos(page);
  await withPhotos(page, /\/api\/v1\/people\/\d+$/, null, () => PHOTO_URL);
  await page.goto(`/emendas/${found!.code}`);
  const author = page.getByText("Autor da emenda").locator("xpath=..");
  await expect(author).toBeVisible();
  await expect(author.getByRole("link").first()).toHaveAttribute("href", `/people/${found!.person.person_id}`);
  await expect(author.locator("[data-avatar]")).toHaveAttribute("data-avatar-state", "photo");
  await expect(author.locator("[data-avatar] img")).toHaveJSProperty("complete", true);
  await page.waitForLoadState("networkidle");
  await expectGates(page);
});

test("an unknown or malformed code is a not-found page, not a crash", async ({ page }) => {
  await page.goto("/emendas/999999999999");
  await expect(page.getByRole("heading", { level: 1, name: "Emenda não encontrada" })).toBeVisible();
  await expectGates(page);
  await page.goto("/emendas/nao-e-uma-emenda");
  await expect(page.getByRole("heading", { level: 1, name: "Emenda não encontrada" })).toBeVisible();
});

test("the person page links each amendment code to its page and counts its convênios", async ({ page, request }) => {
  const found = await amendmentCode(request, true);
  test.skip(!found, "no amendment with convênios loaded (run make amendments-v2 after migration 015)");
  await page.goto(`/people/${found!.person.person_id}`);
  const table = page.getByRole("table", { name: /Emendas/ }).first();
  await expect(table.getByRole("columnheader", { name: "Convênios" })).toBeVisible();
  const link = table.getByRole("link", { name: found!.code }).first();
  await expect(link).toHaveAttribute("href", `/emendas/${found!.code}`);
  await link.click();
  await expect(page).toHaveURL(new RegExp(`/emendas/${found!.code}$`));
  await expect(page.getByRole("heading", { level: 1, name: `Emenda ${found!.code}` })).toBeVisible();
});

test("the money trail shows author, beneficiaries and linked convênios without summing agreement values", async ({ page, request }) => {
  const found = await amendmentCode(request, true);
  test.skip(!found, "no amendment with convênios loaded (run make amendments-v2 after migration 015)");
  await page.goto(`/emendas/${found!.code}`);

  const card = page.getByTestId("amendment-flow-card");
  await expect(card).toBeVisible();
  await expect(card).toContainText("não soma aos pagamentos");

  const wide = (page.viewportSize()?.width ?? 0) >= 640;
  if (wide) {
    const desktop = page.getByTestId("amendment-flow-desktop");
    await expect(desktop).toBeVisible();
    await desktop.locator('g[role="button"]').first().click();
    await expect(page.getByTestId("amendment-flow-selection")).toBeVisible();
  } else {
    const mobile = page.getByTestId("amendment-flow-mobile");
    await expect(mobile).toBeVisible();
    await expect(mobile).toContainText("1. Autor");
    await expect(mobile).toContainText("2. Beneficiários");
    await expect(mobile).toContainText("3. Convênios");
  }

  await page.waitForLoadState("networkidle");
  await expectGates(page);
});
