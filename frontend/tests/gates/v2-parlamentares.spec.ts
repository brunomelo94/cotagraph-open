import { test, expect } from "@playwright/test";
import { expectGates } from "../helpers/gates";
import { readSource } from "../helpers/source";
import {
  airlineSupplier,
  collectiveAuthor,
  crossHousePerson,
  personWithTwoTypes,
  senatorOnly,
  unresolvedAuthor,
} from "../helpers/v2-data";

// Flows that only exist under DATA_READ_SOURCE=v2 (P3-4): senators, cross-house people, collective and
// unresolved authors, the type filter. They run in every gate project (viewport x colour scheme), so
// each page also passes the axe / layout gates. Under legacy they skip: there is nothing to show.
test.beforeEach(async ({ request }) => {
  test.skip((await readSource(request)) !== "v2", "v2 only: the legacy read source has no such pages");
});

test("a senator is a Senador(a) with the party and UF of the mandate, never a deputy", async ({ page, request }) => {
  const sen = await senatorOnly(request);
  test.skip(!sen, "no senator without a Câmara mandate loaded");
  await page.goto(`/people/${sen!.person_id}`);
  await expect(page.getByRole("heading", { level: 1, name: sen!.name })).toBeVisible();
  const label = `Ficha · Senador(a) · ${sen!.party}-${sen!.uf}`;
  await expect(page.getByText(label)).toBeVisible();
  await expect(page.getByText("Deputado(a) federal")).toHaveCount(0);
  await expect(page.getByRole("table", { name: "Mandatos do parlamentar" })).toContainText("Senado Federal");
  await expect(page.getByText(/Mandatos na/)).toHaveCount(0); // one house: no cross-house badge
  await page.waitForLoadState("networkidle");
  await expectGates(page);
});

test("a cross-house person is one page with both mandates; the deputy URL leads to it", async ({ page, request }) => {
  const person = await crossHousePerson(request);
  test.skip(!person, "no person with mandates in both houses loaded");
  await page.goto(`/deputies/${person!.camara_id}`);
  await expect(page).toHaveURL(new RegExp(`/people/${person!.person_id}$`));
  await expect(page.getByRole("heading", { level: 1, name: person!.name })).toBeVisible();
  await expect(page.getByText("Mandatos na Câmara e Senado")).toBeVisible();
  const mandates = page.getByRole("table", { name: "Mandatos do parlamentar" });
  await expect(mandates).toContainText("Câmara dos Deputados");
  await expect(mandates).toContainText("Senado Federal");
  // The current role is the newest mandate's: a former deputy now in the Senado is a senator.
  await expect(page.getByText(/Ficha · Senador\(a\)/)).toBeVisible();
  await page.waitForLoadState("networkidle");
  await expectGates(page);
});

for (const kind of ["bancada", "comissao"] as const) {
  test(`a ${kind} author has its own page and is not a person`, async ({ page, request }) => {
    const author = await collectiveAuthor(request, kind);
    test.skip(!author, `no ${kind} author loaded`);
    await page.goto(`/authors/${author!.author_id}`);
    await expect(page.getByRole("heading", { level: 1, name: author!.name })).toBeVisible();
    await expect(page.getByText(kind === "bancada" ? /Ficha · Bancada estadual/ : /Ficha · Comissão/)).toBeVisible();
    await expect(page.getByText("Autor pendente de identificação")).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Ver no grafo" })).toHaveAttribute("href", `/graph/author_${author!.author_id}`);
    await expect(page.getByRole("combobox", { name: "Ano das emendas" })).toBeVisible();
    await page.waitForLoadState("networkidle");
    await expectGates(page);
  });
}

test("an unresolved author is 'Autor pendente de identificação': a non-person page (CC-5)", async ({ page, request }) => {
  const author = await unresolvedAuthor(request);
  test.skip(!author, "no unresolved author loaded");
  await page.goto(`/authors/${author!.author_id}`);
  await expect(page.getByRole("heading", { level: 1, name: "Autor pendente de identificação" })).toBeVisible();
  const note = page.getByRole("note");
  await expect(note).toContainText("Não é uma pessoa");
  await expect(note).toContainText("não entram nos totais de nenhum parlamentar");
  // never role, party or UF of a person
  await expect(page.getByText(/Deputado\(a\) federal|Senador\(a\)/)).toHaveCount(0);
  await expect(page.getByText(/Ficha · Autor de emendas/)).toBeVisible();
  await page.waitForLoadState("networkidle");
  await expectGates(page);
});

test("search keeps unresolved authors out of 'Parlamentares'", async ({ page, request }) => {
  const author = await unresolvedAuthor(request);
  test.skip(!author, "no unresolved author loaded");
  const width = page.viewportSize()!.width;
  await page.goto("/");
  if (width < 1024) await page.getByRole("button", { name: "Buscar" }).click();
  await page.getByRole("combobox", { name: /Buscar/ }).fill(author!.name);
  const authors = page.getByRole("group", { name: "Autores de emendas" });
  await expect(authors.getByRole("option", { name: new RegExp(author!.name, "i") }).first()).toBeVisible();
  await expect(authors.getByRole("option").first()).toContainText("Autor pendente de identificação");
  const people = page.getByRole("group", { name: "Parlamentares" });
  await expect(people.getByRole("option", { name: new RegExp(`^${author!.name}\\b`, "i") })).toHaveCount(0);
});

test("search finds a senator under Parlamentares with the Senador(a) label", async ({ page, request }) => {
  const sen = await senatorOnly(request);
  test.skip(!sen, "no senator loaded");
  const width = page.viewportSize()!.width;
  await page.goto("/");
  if (width < 1024) await page.getByRole("button", { name: "Buscar" }).click();
  await page.getByRole("combobox", { name: /Buscar/ }).fill(sen!.name);
  const people = page.getByRole("group", { name: "Parlamentares" });
  const option = people.getByRole("option", { name: new RegExp(sen!.name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "i") }).first();
  await expect(option).toContainText("Senador(a)");
  await option.click();
  await expect(page).toHaveURL(new RegExp(`/people/${sen!.person_id}$`));
});

test("the type filter narrows the amendments table to one type", async ({ page, request }) => {
  const found = await personWithTwoTypes(request);
  test.skip(!found, "no person with two amendment types loaded");
  await page.goto(`/people/${found!.person.person_id}`);
  const filter = page.getByRole("combobox", { name: "Tipo de emenda" });
  await expect(filter).toBeVisible();
  await filter.click();
  const options = await page.getByRole("option").allTextContents();
  expect(options.length).toBe(found!.types.length + 1); // "Todos os tipos" + one per loaded type
  await page.getByRole("option").nth(1).click();
  const chosen = (await filter.textContent())!.trim();
  const section = page.locator("section", { has: page.getByRole("heading", { name: "Emendas", exact: true }) });
  const typeCells = section.locator('td:nth-child(2)');
  await expect(typeCells.first()).toBeVisible();
  for (const cell of await typeCells.allTextContents()) expect(cell.trim()).toBe(chosen);
  await expectGates(page);
});

test("a named airline without CNPJ has a supplier page", async ({ page, request }) => {
  const airline = await airlineSupplier(request);
  test.skip(!airline, "no supplier without CNPJ loaded");
  await page.goto(`/suppliers/${airline!.id}`);
  await expect(page.getByRole("heading", { level: 1, name: airline!.name })).toBeVisible();
  await expect(page.getByText(/Ficha · Empresa aérea \(sem CNPJ\)/)).toBeVisible();
  await expect(page.getByRole("table", { name: "Pagadores desta empresa" })).toBeVisible();
  await page.waitForLoadState("networkidle");
  await expectGates(page);
});

test("the Parlamentares list filters by house", async ({ page }) => {
  await page.goto("/people?house=senado");
  const table = page.getByRole("table", { name: "Lista de parlamentares" });
  await expect(table).toBeVisible();
  const roles = await table.locator("td:nth-child(2)").allTextContents();
  expect(roles.length).toBeGreaterThan(0);
  for (const r of roles) expect(r).toContain("Senador(a)");
  await expect(page.getByRole("combobox", { name: "Casa" })).toHaveText("Senado Federal");
  await expectGates(page);
});
