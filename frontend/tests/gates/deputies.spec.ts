import { test, expect } from "@playwright/test";
import { expectGates } from "../helpers/gates";
import { readSource } from "../helpers/source";

test("parlamentares list passes gates and filters are labelled", async ({ page, request }) => {
  const source = await readSource(request);
  await page.goto(source === "v2" ? "/people" : "/deputies");
  const title = source === "v2" ? "Parlamentares" : "Deputados";
  await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Partido" })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Estado" })).toBeVisible();
  if (source === "v2") await expect(page.getByRole("combobox", { name: "Casa" })).toBeVisible();
  await expect(
    page.getByRole("table", { name: source === "v2" ? "Lista de parlamentares" : "Lista de deputados" }),
  ).toBeVisible();
  await expectGates(page);
});

test("the old /deputies URL still shows the list (compatibility, CC-1)", async ({ page, request }) => {
  const source = await readSource(request);
  await page.goto("/deputies");
  await expect(
    page.getByRole("heading", { level: 1, name: source === "v2" ? "Parlamentares" : "Deputados" }),
  ).toBeVisible();
  await expect(page.getByRole("table")).toBeVisible();
});

test("API failure shows retry", async ({ page }) => {
  await page.route(/\/api\/v1\/(deputies|people)(\?|$)/, (r) => r.fulfill({ status: 500, body: "boom" }));
  await page.goto("/people");
  await expect(page.getByRole("button", { name: "Tentar novamente" })).toBeVisible();
  await expectGates(page);
});
