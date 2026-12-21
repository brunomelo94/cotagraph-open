import { test, expect } from "@playwright/test";
import { expectGates } from "../helpers/gates";

test("deputy graph passes gates incl. label overlap", async ({ page }) => {
  await page.goto("/graph/deputy_69871?limit=50&e2e=1");
  await expect(page.getByRole("heading", { level: 1, name: /Bacelar/i })).toBeVisible();
  await expect(page.getByRole("slider", { name: "Vizinhos" })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Tipo de ligação" })).toBeVisible();
  await expect(page.getByText("Emendas", { exact: true }).first()).toBeVisible(); // legend lists edges
  await expectGates(page, { graph: true });
});

test("company graph has company context", async ({ page }) => {
  await page.goto("/graph/beneficiary_07319323000191?e2e=1");
  await expect(page.getByRole("link", { name: "← Empresa" })).toHaveAttribute("href", "/companies/07319323000191");
  await expect(page.getByText(/Clique em um deputado/)).toHaveCount(0);
  await expectGates(page, { graph: true });
});

test("hand-edited invalid params do not break the request", async ({ page }) => {
  await page.goto("/graph/deputy_69871?limit=abc&max_payers=0&e2e=1");
  await expect(page.getByRole("heading", { level: 1, name: /Bacelar/i })).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});
