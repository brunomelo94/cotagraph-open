import { test, expect, type Page } from "@playwright/test";
import { expectGates } from "../helpers/gates";
import { clickAndRead, clickAndReadBytes, fakeCsv, fakeXlsx } from "../helpers/download";
import { readSource } from "../helpers/source";
import { indicatorCatalogue, indicatorTotal, indicatorWithRows } from "../helpers/v2-data";
import { DISCLAIMER_PT } from "../../src/lib/labels";
import { findForbiddenTerms } from "../../src/lib/indicators";

// The /indicadores page (journalism plan A7, CC-5 option A, ADR-024; B3 added the eighth, ADR-031 the ninth): nine neutral statistical indicators
// with filters in the URL, Excel (primary) and CSV downloads (clean tables, with feedback) plus a LEIA-ME that carries their
// provenance, and a mandatory, non-dismissable disclaimer. The records are found through the API, so the flows survive re-ingestion; a stack whose
// indicator views are empty skips with the reason. CSV links are fetched through the dev proxy (same
// origin); no test touches an external host.

test.beforeEach(async ({ request }) => {
  test.skip((await readSource(request)) !== "v2", "v2 only: the indicators need the v2 read model");
});

async function total(page: Page): Promise<number> {
  const text = (await page.getByTestId("indicator-total").textContent()) ?? "";
  return Number(text.replace(/\D/g, ""));
}

test("the page lists the nine indicators with their title, rule and the full disclaimer", async ({ page, request }) => {
  const catalogue = await indicatorCatalogue(request);
  expect(catalogue.length).toBe(9);
  await page.goto("/indicadores");
  await expect(page.getByRole("heading", { level: 1, name: "Indicadores de Concentração e Recorrência" })).toBeVisible();

  const cards = page.getByRole("list", { name: "Indicadores" }).getByRole("listitem");
  await expect(cards).toHaveCount(9);
  for (const ind of catalogue) await expect(cards.getByRole("button", { name: new RegExp(ind.title.slice(0, 30)) })).toBeVisible();

  const banner = page.getByTestId("methodology-banner");
  await expect(banner).toBeVisible();
  expect((await banner.textContent())?.replace(/\s+/g, " ").trim()).toBe(DISCLAIMER_PT);
  await expect(banner).toContainText("não constitui acusação, indício ou prova de irregularidade, ilegalidade ou improbidade");
  await page.waitForLoadState("networkidle");
  await expectGates(page);
});

test("the disclaimer cannot be dismissed, and every indicator's detail repeats it", async ({ page, request }) => {
  await page.goto("/indicadores");
  const banner = page.getByTestId("methodology-banner");
  await expect(banner).toBeVisible();
  // Nothing in it is interactive, and no control on the page offers to hide it.
  expect(await banner.locator("button, a, input, [role=button], summary").count()).toBe(0);
  await expect(page.getByRole("button", { name: /fechar|dispensar|ocultar|entendi|aceitar|não mostrar/i })).toHaveCount(0);

  for (const ind of await indicatorCatalogue(request)) {
    await page.getByRole("button", { name: new RegExp(ind.title.slice(0, 30)) }).click();
    await expect(page.getByTestId("indicator-detail")).toContainText("não constitui acusação, indício ou prova de irregularidade");
    await expect(page.getByTestId("methodology-banner")).toBeVisible();
  }
  await page.reload();
  await expect(page.getByTestId("methodology-banner")).toBeVisible();
});

test("every thing the page says about the indicators is neutral wording", async ({ page }) => {
  await page.goto("/indicadores");
  await expect(page.getByTestId("indicator-detail")).toBeVisible();
  const text = (await page.locator("main, body").first().innerText()).replace(/\s+/g, " ");
  expect(findForbiddenTerms(text), text).toEqual([]);
});

test("the legal-nature filter narrows the table to what the API says", async ({ page, request }) => {
  const ind = await indicatorWithRows(request, { filter: "legal_nature_group" });
  test.skip(!ind, "no indicator rows loaded (the read model has no indicator rows)");
  const all = await indicatorTotal(request, ind!.code);
  const groups = ["for_profit", "nonprofit", "public", "unknown"];
  const totals = await Promise.all(groups.map((g) => indicatorTotal(request, ind!.code, `legal_nature_group=${g}`)));
  const narrowing = groups.find((_, i) => totals[i]! > 0 && totals[i]! < all!);
  const empty = groups.find((_, i) => totals[i] === 0);
  test.skip(!narrowing && !empty, "the legal-nature filter does not change the result of any indicator on this data");

  await page.goto(`/indicadores?i=${ind!.code}`);
  await expect(page.getByTestId("indicator-total")).toBeVisible();
  expect(await total(page)).toBe(all);

  const labels: Record<string, string> = {
    for_profit: "Empresas (fins lucrativos)",
    nonprofit: "Entidades sem fins lucrativos",
    public: "Entes públicos",
    unknown: "Outras naturezas ou não informada",
  };
  const pick = narrowing ?? empty!;
  await page.getByRole("combobox", { name: "Natureza jurídica" }).click();
  await page.getByRole("option", { name: labels[pick] }).click();
  await expect(page).toHaveURL(new RegExp(`natureza=${pick}`));
  if (totals[groups.indexOf(pick)] === 0) {
    await expect(page.getByText("Nenhum resultado para os filtros escolhidos.")).toBeVisible();
  } else {
    await expect.poll(() => total(page)).toBe(totals[groups.indexOf(pick)]);
  }
  await page.waitForLoadState("networkidle");
  await expectGates(page);

  await page.getByRole("button", { name: "Limpar filtros" }).click();
  await expect.poll(() => total(page)).toBe(all);
});

test("a filtered list is a link: the URL restores the filter and the count", async ({ page, request }) => {
  const ind = await indicatorWithRows(request, { filter: "min_brl", min: 2 });
  test.skip(!ind, "no indicator with two rows loaded");
  const first = await (await request.get(`/api/v1/indicators/${ind!.code}?limit=200`)).json();
  const values: number[] = first.items.map((r: { measure_brl: number }) => r.measure_brl).sort((a: number, b: number) => a - b);
  const min = values[values.length - 1]; // keeps only the largest value(s)
  const expected = await indicatorTotal(request, ind!.code, `min_brl=${min}`);
  test.skip(expected === undefined || expected >= values.length, "the minimum value does not narrow this indicator");

  await page.goto(`/indicadores?i=${ind!.code}&min=${min}`);
  await expect(page.getByLabel("Valor mínimo (R$)")).toHaveValue(String(min));
  await expect.poll(() => total(page)).toBe(expected);

  // Typing a value applies it on Enter.
  await page.getByLabel("Valor mínimo (R$)").fill("0");
  await page.getByLabel("Valor mínimo (R$)").press("Enter");
  await expect.poll(() => total(page)).toBe(await indicatorTotal(request, ind!.code, "min_brl=0"));
});

test("only the filters an indicator supports are offered, and a filter it lacks in the URL is ignored", async ({ page, request }) => {
  const catalogue = await indicatorCatalogue(request);
  const noHouse = catalogue.find((i) => !i.filters.includes("house"));
  test.skip(!noHouse, "every indicator has a house filter");
  await page.goto(`/indicadores?i=${noHouse!.code}&casa=camara`);
  await expect(page.getByTestId("indicator-detail")).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Casa" })).toHaveCount(0);
  // The list still loads (the API would answer 422 to `house` here), with no error state.
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.getByRole("combobox", { name: "Natureza jurídica" })).toBeVisible();
});

const DATE_IN_NAME = /\d{4}-\d{2}-\d{2}/;
const CSV_LABEL = "Baixar CSV (usuários avançados de planilhas)";
const XLSX_LABEL = "Baixar planilha (Excel)";

test("CSV downloads: the list and each row's evidence are buttons whose files are clean tables", async ({ page, request }) => {
  const ind = await indicatorWithRows(request);
  test.skip(!ind, "no indicator rows loaded");
  await page.goto(`/indicadores?i=${ind!.code}`);
  const list = page.getByRole("button", { name: CSV_LABEL });
  await expect(list).toBeVisible();
  await expect(page.getByRole("button", { name: "Baixar LEIA-ME (.txt)" }).first()).toBeVisible();
  const rows = await total(page);

  // The file the browser saves: a readable name, the header on line 1, no `#` lines, and the disclaimer not in it.
  const csv = await clickAndRead(page, list);
  expect(csv.name).toMatch(new RegExp(`^cotagraph_${ind!.code.replace(/_/g, "-")}_.*${DATE_IN_NAME.source}\\.csv$`));
  expect(csv.name).not.toMatch(/person_|supplier_|author_|beneficiary_/);
  expect(csv.text.startsWith("\ufeff")).toBe(true);
  const lines = csv.text.replace(/^\ufeff/, "").trimEnd().split("\r\n");
  expect(lines[0]).toMatch(/^Posição;/);
  expect(lines.some((l) => l.startsWith("#"))).toBe(false);
  expect(lines.length - 1).toBe(rows);
  expect(csv.text).not.toContain("Aviso legal");
  await expect(page.getByTestId("download-list-status")).toHaveText(new RegExp(`^Arquivo baixado: ${rows.toLocaleString("pt-BR")} ${rows === 1 ? "linha" : "linhas"}\\.$`));

  // Its LEIA-ME carries what used to head the CSV: the rule, the sources and the disclaimer.
  const readme = await clickAndRead(page, page.getByTestId("download-list-readme"));
  expect(readme.name).toMatch(new RegExp(`^cotagraph_.*${DATE_IN_NAME.source}_LEIA-ME\\.txt$`));
  expect(readme.text.replace(/\s+/g, " ")).toContain(DISCLAIMER_PT);
  expect(readme.text).toContain("FONTES E DATAS DE CARGA");
  await expect(page.getByTestId("download-list-readme-status")).toHaveText("Arquivo baixado.");

  // Each row offers its evidence and the LEIA-ME of that evidence.
  const evidence = page.getByRole("button", { name: /Baixar evidências \(CSV\)/ });
  await expect(evidence.first()).toBeVisible();
  const file = await clickAndRead(page, evidence.first());
  expect(file.name).toMatch(new RegExp(`^cotagraph_evidencias_${ind!.code.replace(/_/g, "-")}_.*\\.csv$`));
  expect(file.name).not.toMatch(/person_|supplier_|author_|beneficiary_/);
  const header = file.text.replace(/^\ufeff/, "").split("\r\n")[0];
  expect(header).toContain("Identificador da linha na fonte");
  expect(header).not.toMatch(/row_key|entity_id|siop/i);
  const evidenceReadme = await clickAndRead(page, page.getByRole("button", { name: /Baixar LEIA-ME \(\.txt\)/ }).nth(1));
  expect(evidenceReadme.text).toContain("Evidências de uma linha de indicador");
  expect(evidenceReadme.text.replace(/\s+/g, " ")).toContain(DISCLAIMER_PT);
});

test("before the click the page says how many rows the file holds and under which filters, and the LEIA-ME is readable on the page", async ({ page, request }) => {
  const ind = await indicatorWithRows(request, { filter: "legal_nature_group" });
  test.skip(!ind, "no indicator rows loaded");
  await page.goto(`/indicadores?i=${ind!.code}&natureza=for_profit`);
  const rows = await indicatorTotal(request, ind!.code, "legal_nature_group=for_profit");
  const summary = page.getByTestId("download-summary");
  if (rows === 0) {
    await expect(summary).toHaveText("Nenhuma linha para baixar com os filtros escolhidos.");
    await expect(page.getByTestId("download-list")).toHaveAttribute("aria-disabled", "true");
    return;
  }
  await expect(summary).toContainText(rows === 1 ? "a única linha" : `todas as ${rows!.toLocaleString("pt-BR")} linhas`);
  await expect(summary).toContainText("Natureza jurídica: Empresas (fins lucrativos)");

  // The same text the LEIA-ME file holds, on the page, with the filter in Portuguese (not `legal_nature_group`).
  await page.getByText("Ver o LEIA-ME deste arquivo").click();
  const text = page.getByTestId("readme-text");
  await expect(text).toContainText("FILTROS");
  await expect(text).toContainText("Natureza jurídica: Empresas (fins lucrativos)");
  expect((await text.textContent())?.replace(/\s+/g, " ")).toContain(DISCLAIMER_PT);
  expect(await text.textContent()).not.toContain("legal_nature_group");
  await page.waitForLoadState("networkidle");
  await expectGates(page);                                     // no overflow, no a11y violation with the text open
  expect(findForbiddenTerms(((await page.locator("main, body").first().innerText()) ?? "").replace(/\s+/g, " "))).toEqual([]);
});

test("a filtered list's download carries the filters in its name and in its LEIA-ME, not in the table", async ({ page, request }) => {
  const ind = await indicatorWithRows(request, { filter: "legal_nature_group" });
  test.skip(!ind, "no indicator rows loaded");
  const rows = await indicatorTotal(request, ind!.code, "legal_nature_group=for_profit");
  test.skip(!rows, "no for-profit rows in this indicator");
  await page.goto(`/indicadores?i=${ind!.code}&natureza=for_profit`);
  await expect(page.getByTestId("download-summary")).toContainText(/linha/);
  const csv = await clickAndRead(page, page.getByTestId("download-list"));
  expect(csv.name).toContain("_empresas_");
  expect(csv.text).not.toContain("for_profit");
  expect(csv.text.replace(/^\ufeff/, "").trimEnd().split("\r\n").length - 1).toBe(rows);
  const readme = await clickAndRead(page, page.getByTestId("download-list-readme"));
  expect(readme.text).toContain("- Natureza jurídica: Empresas (fins lucrativos)");
});

test("Excel is the primary download: first and prominent, then the CSV for power users, with a help note on accents", async ({ page, request }) => {
  const ind = await indicatorWithRows(request);
  test.skip(!ind, "no indicator rows loaded");
  await page.goto(`/indicadores?i=${ind!.code}`);
  const panel = page.getByTestId("download-panel");
  const buttons = panel.getByRole("button", { name: /^Baixar / });
  await expect(buttons.nth(0)).toHaveText(XLSX_LABEL);
  await expect(buttons.nth(1)).toHaveText(CSV_LABEL);
  await expect(buttons.nth(2)).toHaveText("Baixar LEIA-ME (.txt)");
  // Primary = the bordered button; the CSV and the LEIA-ME are links in look.
  await expect(page.getByTestId("download-list-xlsx")).toHaveClass(/border-ink/);
  await expect(page.getByTestId("download-list")).not.toHaveClass(/border-ink/);
  const help = page.getByTestId("download-help");
  await expect(help).toContainText("acentos");
  await expect(help).toContainText("UTF-8");
  await expect(help).toContainText("planilha Excel");
});

test("Excel downloads: the list and each row's evidence are .xlsx files with the row count confirmed", async ({ page, request }) => {
  const ind = await indicatorWithRows(request);
  test.skip(!ind, "no indicator rows loaded");
  await page.goto(`/indicadores?i=${ind!.code}`);
  const rows = await total(page);

  const list = await clickAndReadBytes(page, page.getByRole("button", { name: XLSX_LABEL }));
  expect(list.name).toMatch(new RegExp(`^cotagraph_${ind!.code.replace(/_/g, "-")}_.*${DATE_IN_NAME.source}\\.xlsx$`));
  expect(list.name).not.toMatch(/person_|supplier_|author_|beneficiary_/);
  expect(list.bytes.subarray(0, 2).toString("latin1")).toBe("PK");        // a zip container: an Open XML workbook
  await expect(page.getByTestId("download-list-xlsx-status")).toHaveText(
    new RegExp(`^Arquivo baixado: ${rows.toLocaleString("pt-BR")} ${rows === 1 ? "linha" : "linhas"}\\.$`),
  );

  const evidence = page.getByRole("button", { name: /Baixar evidências \(Excel\)/ });
  await expect(evidence.first()).toBeVisible();
  const file = await clickAndReadBytes(page, evidence.first());
  expect(file.name).toMatch(new RegExp(`^cotagraph_evidencias_${ind!.code.replace(/_/g, "-")}_.*\\.xlsx$`));
  expect(file.name).not.toMatch(/person_|supplier_|author_|beneficiary_/);
  expect(file.bytes.subarray(0, 2).toString("latin1")).toBe("PK");
  await expect(page.getByText(/^Arquivo baixado: \d+ (linha|linhas)\.$/).first()).toBeVisible();
});

test.describe("Excel download button states", () => {
  const XLSX = "**/api/v1/indicators/*/export.xlsx*";

  test("it shows progress, stays inactive while the file is generated, then confirms with the row count", async ({ page, request }) => {
    const ind = await indicatorWithRows(request);
    test.skip(!ind, "no indicator rows loaded");
    let release!: () => void;
    const gate = new Promise<void>((resolve) => (release = resolve));
    let requests = 0;
    await page.route(XLSX, async (route) => {
      requests += 1;
      await gate;
      await route.fulfill(fakeXlsx(12426));
    });
    await page.goto(`/indicadores?i=${ind!.code}`);
    const button = page.getByTestId("download-list-xlsx");
    await expect(button).toHaveText(XLSX_LABEL);
    const saved = page.waitForEvent("download");
    await button.click();
    await expect(button).toHaveText("Gerando arquivo…");
    await expect(button).toHaveAttribute("aria-disabled", "true");
    await expect(page.getByTestId("download-list-xlsx-status")).toHaveText("Gerando arquivo…");
    await button.click({ force: true });                                  // a second click while it runs is ignored
    release();
    expect((await saved).suggestedFilename()).toBe("cotagraph_teste_2026-11-11.xlsx");
    await expect(page.getByTestId("download-list-xlsx-status")).toHaveText(/^Arquivo baixado: 12\.426 linhas\.$/);
    await expect(button).toHaveText(XLSX_LABEL);
    expect(requests).toBe(1);
    await expect(page.getByRole("alert")).toHaveCount(0);
  });

  test("a server error is explained in Portuguese, announced as an alert, and a retry works", async ({ page, request }) => {
    const ind = await indicatorWithRows(request);
    test.skip(!ind, "no indicator rows loaded");
    let calls = 0;
    await page.route(XLSX, (route) => {
      calls += 1;
      return calls === 1
        ? route.fulfill({ status: 500, contentType: "application/json", body: '{"detail":"Internal Server Error"}' })
        : route.fulfill(fakeXlsx(2));
    });
    await page.goto(`/indicadores?i=${ind!.code}`);
    const button = page.getByTestId("download-list-xlsx");
    await button.click();
    const alert = page.getByRole("alert");
    await expect(alert).toHaveText(/Não foi possível gerar o arquivo\. Verifique sua conexão e tente novamente em instantes\./);
    expect(await alert.textContent()).not.toMatch(/500|detail|Internal/);
    await expect(button).toHaveText(XLSX_LABEL);
    await expect(button).not.toHaveAttribute("aria-disabled", "true");
    await button.click();
    await expect(page.getByTestId("download-list-xlsx-status")).toHaveText("Arquivo baixado: 2 linhas.");
    await expect(page.getByRole("alert")).toHaveCount(0);
    expect(calls).toBe(2);
  });

  test("a refused request says to revisit the filters, and the evidence button gives the same feedback", async ({ page, request }) => {
    const ind = await indicatorWithRows(request);
    test.skip(!ind, "no indicator rows loaded");
    await page.route(XLSX, (route) => route.fulfill({ status: 422, contentType: "application/json", body: '{"detail":[]}' }));
    await page.route("**/api/v1/indicators/*/*/evidence.xlsx", (route) => route.fulfill(fakeXlsx(5)));
    await page.goto(`/indicadores?i=${ind!.code}`);
    await page.getByTestId("download-list-xlsx").click();
    await expect(page.getByRole("alert")).toContainText("Revise os filtros");
    await page.getByRole("button", { name: /Baixar evidências \(Excel\)/ }).first().click();
    await expect(page.getByText("Arquivo baixado: 5 linhas.")).toHaveCount(1);
  });
});

// The button states run against canned answers: they must be seen while the file is "being generated", and the
// failure of the server must be provoked, which no real data allows.
test.describe("download button states", () => {
  const LIST = "**/api/v1/indicators/*/export.csv*";

  test("it shows progress, stays inactive while the file is generated, then confirms with the row count", async ({ page, request }) => {
    const ind = await indicatorWithRows(request);
    test.skip(!ind, "no indicator rows loaded");
    let release!: () => void;
    const gate = new Promise<void>((resolve) => (release = resolve));
    let requests = 0;
    await page.route(LIST, async (route) => {
      requests += 1;
      await gate;
      await route.fulfill(fakeCsv(12426));
    });
    await page.goto(`/indicadores?i=${ind!.code}`);
    const button = page.getByTestId("download-list");
    await expect(button).toHaveText(CSV_LABEL);

    const saved = page.waitForEvent("download");
    await button.click();
    await expect(button).toHaveText("Gerando arquivo…");
    await expect(button).toHaveAttribute("aria-disabled", "true");
    await expect(page.getByTestId("download-list-status")).toHaveText("Gerando arquivo…");
    await button.click({ force: true });                                  // a second click while it runs is ignored
    release();
    await saved;
    await expect(page.getByTestId("download-list-status")).toHaveText(/^Arquivo baixado: 12\.426 linhas\.$/);
    await expect(button).toHaveText(CSV_LABEL);
    await expect(button).not.toHaveAttribute("aria-disabled", "true");
    expect(requests).toBe(1);
    await expect(page.getByRole("alert")).toHaveCount(0);
  });

  test("the file is saved under the name the server chose", async ({ page, request }) => {
    const ind = await indicatorWithRows(request);
    test.skip(!ind, "no indicator rows loaded");
    await page.route(LIST, (route) => route.fulfill(fakeCsv(3)));
    await page.goto(`/indicadores?i=${ind!.code}`);
    const csv = await clickAndRead(page, page.getByTestId("download-list"));
    expect(csv.name).toBe("cotagraph_teste_2026-11-11.csv");
    expect(csv.text).toBe(fakeCsv(3).body);
    await expect(page.getByTestId("download-list-status")).toHaveText("Arquivo baixado: 3 linhas.");
  });

  test("a server error is explained in Portuguese, announced as an alert, and a retry works", async ({ page, request }) => {
    const ind = await indicatorWithRows(request);
    test.skip(!ind, "no indicator rows loaded");
    let calls = 0;
    await page.route(LIST, (route) => {
      calls += 1;
      return calls === 1
        ? route.fulfill({ status: 500, contentType: "application/json", body: '{"detail":"Internal Server Error"}' })
        : route.fulfill(fakeCsv(2));
    });
    await page.goto(`/indicadores?i=${ind!.code}`);
    const button = page.getByTestId("download-list");
    await button.click();
    const alert = page.getByRole("alert");
    await expect(alert).toHaveText(/Não foi possível gerar o arquivo\. Verifique sua conexão e tente novamente em instantes\./);
    expect(await alert.textContent()).not.toMatch(/500|detail|Internal/);
    await expect(button).toHaveText(CSV_LABEL);
    await expect(button).not.toHaveAttribute("aria-disabled", "true");

    await button.click();
    await expect(page.getByTestId("download-list-status")).toHaveText("Arquivo baixado: 2 linhas.");
    await expect(page.getByRole("alert")).toHaveCount(0);
    expect(calls).toBe(2);
  });

  test("a network failure and a refused request each get a message that fits", async ({ page, request }) => {
    const ind = await indicatorWithRows(request);
    test.skip(!ind, "no indicator rows loaded");
    await page.route(LIST, (route) => route.abort("connectionfailed"));
    await page.goto(`/indicadores?i=${ind!.code}`);
    await page.getByTestId("download-list").click();
    await expect(page.getByRole("alert")).toContainText("Verifique sua conexão");

    await page.unroute(LIST);
    await page.route(LIST, (route) => route.fulfill({ status: 422, contentType: "application/json", body: '{"detail":[]}' }));
    await page.getByTestId("download-list").click();
    await expect(page.getByRole("alert")).toContainText("Revise os filtros");
  });

  test("the LEIA-ME button and each row's evidence button give the same feedback", async ({ page, request }) => {
    const ind = await indicatorWithRows(request);
    test.skip(!ind, "no indicator rows loaded");
    await page.route("**/api/v1/indicators/*/leia-me.txt*", (route) => route.fulfill({ status: 503, body: "" }));
    await page.route("**/api/v1/indicators/*/*/evidence.csv", (route) => route.fulfill(fakeCsv(5)));
    await page.goto(`/indicadores?i=${ind!.code}`);
    await page.getByTestId("download-list-readme").click();
    await expect(page.getByRole("alert").first()).toContainText("Não foi possível gerar o arquivo");
    const first = page.getByRole("button", { name: /Baixar evidências \(CSV\)/ }).first();
    await first.click();
    await expect(page.getByText("Arquivo baixado: 5 linhas.")).toHaveCount(1);
  });

  test("the live regions exist before they speak, so every state is announced", async ({ page, request }) => {
    const ind = await indicatorWithRows(request);
    test.skip(!ind, "no indicator rows loaded");
    await page.goto(`/indicadores?i=${ind!.code}`);
    const status = page.getByTestId("download-list-status");
    await expect(status).toBeAttached();
    expect(await status.getAttribute("role")).toBe("status");
    expect(await status.getAttribute("aria-live")).toBe("polite");
    await expect(status).toHaveText("");
  });
});

test("rows lead to the supplier and to the person or author pages", async ({ page, request }) => {
  const ind = await indicatorWithRows(request);
  test.skip(!ind, "no indicator rows loaded");
  await page.goto(`/indicadores?i=${ind!.code}`);
  const table = page.getByRole("table", { name: /^Indicador:/ });
  await expect(table).toBeVisible();
  const hrefs = await table.getByRole("link").evaluateAll((els) => els.map((e) => e.getAttribute("href") ?? ""));
  const internal = hrefs.filter((h) => !h.startsWith("/api/"));
  expect(internal.length).toBeGreaterThan(0);
  for (const h of internal) expect(h).toMatch(/^\/(companies|suppliers|people|authors)\/[\w-]+$/);
  expect(internal.some((h) => /^\/(companies|suppliers)\//.test(h))).toBe(true);
});

test("the navigation has an Indicadores entry that opens the page", async ({ page }) => {
  await page.goto("/");
  const wide = (page.viewportSize()?.width ?? 0) >= 1024;
  if (wide) {
    await page.getByRole("navigation", { name: "Principal" }).getByRole("link", { name: "Indicadores" }).click();
  } else {
    await page.getByRole("button", { name: "Abrir menu" }).click();
    await page.getByRole("navigation", { name: "Principal (menu)" }).getByRole("link", { name: "Indicadores" }).click();
  }
  await expect(page).toHaveURL(/\/indicadores$/);
  await expect(page.getByRole("heading", { level: 1, name: "Indicadores de Concentração e Recorrência" })).toBeVisible();
  if (wide) {
    await expect(page.getByRole("navigation", { name: "Principal" }).getByRole("link", { name: "Indicadores" })).toHaveAttribute("aria-current", "page");
  }
});

test("the scatter plot visualizes indicator rows including large indicators with neutral wording and selectable points", async ({ page, request }) => {
  const ind = (await indicatorWithRows(request, { min: 2 })) ?? (await indicatorWithRows(request));
  test.skip(!ind, "no indicator rows loaded");
  // Prefer a large indicator like recorrencia when available to verify capped top-200 rendering.
  const catalogue = await indicatorCatalogue(request);
  const target = catalogue.find((i) => i.code === "recorrencia" && i.row_count > 200) ?? ind!;

  await page.goto(`/indicadores?i=${target.code}`);
  const scatter = page.getByTestId("indicator-scatter-card");
  await expect(scatter).toBeVisible();
  if (target.row_count > 200) {
    await expect(scatter).toContainText("200 primeiros registros");
  }

  await scatter.locator('g[role="button"]').first().click();
  await expect(page.getByTestId("indicator-scatter-selection")).toBeVisible();

  const text = (await page.locator("main, body").first().innerText()).replace(/\s+/g, " ");
  expect(findForbiddenTerms(text), text).toEqual([]);

  await page.waitForLoadState("networkidle");
  await expectGates(page);
});
