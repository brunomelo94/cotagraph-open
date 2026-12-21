import { test, expect } from "@playwright/test";
import { layoutIssues } from "../helpers/layout-lint";

test.beforeEach(async ({ page }) => {
  await page.goto("/__ds");
});

test("no horizontal page scroll", async ({ page }) => {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth
  );
  expect(overflow).toBeLessThanOrEqual(1);
});

test("navigation reachable at every width", async ({ page }) => {
  const width = page.viewportSize()!.width;
  if (width < 1024) {
    await page.getByRole("button", { name: "Abrir menu" }).click();
    const dialog = page.getByRole("dialog", { name: "Menu" });
    await expect(dialog.getByRole("link", { name: /^(Deputados|Parlamentares)$/ })).toBeVisible();
  } else {
    await expect(
      page.getByRole("navigation", { name: "Principal" }).getByRole("link", { name: /^(Deputados|Parlamentares)$/ })
    ).toBeVisible();
  }
});

test("theme toggle flips and persists", async ({ page }) => {
  const width = page.viewportSize()!.width;
  if (width < 1024) await page.getByRole("button", { name: "Abrir menu" }).click();
  const before = await page.evaluate(() => document.documentElement.dataset.theme);
  await page.getByRole("button", { name: "Alternar tema" }).click();
  const after = await page.evaluate(() => document.documentElement.dataset.theme);
  expect(after).not.toBe(before);
  await page.reload();
  expect(await page.evaluate(() => document.documentElement.dataset.theme)).toBe(after);
});

test("footer states independence and sources", async ({ page }) => {
  await expect(page.getByText("Projeto independente e não oficial")).toBeVisible();
  await expect(page.getByText(/Câmara dos Deputados/)).toBeVisible();
});

test("search opens and is labelled", async ({ page }) => {
  const width = page.viewportSize()!.width;
  if (width < 1024) await page.getByRole("button", { name: "Buscar" }).click();
  const searchInput = page.getByRole("combobox", { name: /Buscar/ });
  await expect(searchInput).toBeVisible();
  
  await searchInput.fill("pantanal");
  await expect(page.getByRole("option").first()).toBeVisible();
  
  const issues = await layoutIssues(page);
  expect(issues.find((i) => i.kind === "page-overflow")).toBeUndefined();
});
