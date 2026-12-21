import { test, expect } from "@playwright/test";
import { stubOfficialPhotos } from "../helpers/photos";

// Official photos are hotlinked (ADR-025); the baselines never depend on the houses' servers.
test.beforeEach(async ({ page }) => {
  await stubOfficialPhotos(page);
});

const screens = [
  ["dashboard", "/"],
  ["deputies", "/deputies"],
  ["deputy", "/deputies/69871"],
  ["company", "/companies/07319323000191"],
  ["indicadores", "/indicadores"],
  ["graph", "/graph/deputy_69871?limit=20"],
] as const;

for (const [name, path] of screens) {
  test(`screen: ${name}`, async ({ page }) => {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    await page.evaluate(() => document.fonts.ready);
    await expect(page).toHaveScreenshot(`${name}.png`, {
      fullPage: true,
      animations: "disabled",
      mask: [
        page.getByText(/Atualizado em/),
        page.locator('.font-mono'),
        page.locator('tbody td.text-right, tbody td [class*="font-mono"], tbody a'),
        page.locator('li > div.col-span-2.h-3\\.5'),
        page.locator('canvas'),
        page.locator('[data-slot="stat-note"]'),
        page.locator('.text-label.sm\\:ml-auto'),
        page.locator('.recharts-wrapper'),
        page.getByText(/Página \d+ de \d+/),
        page.getByText(/Mostrando \d+ de \d+ vizinhos/)
      ],
      maxDiffPixelRatio: 0.01,
    });
  });
}

test("screen: search open", async ({ page }) => {
  await page.goto("/");
  await page.waitForLoadState("networkidle");
  await page.getByRole("combobox", { name: /Buscar/ }).fill("pantanal");
  await expect(page.getByRole("option").first()).toBeVisible();
  // Screenshot only the listbox: masks are overlays in page coordinates, so
  // options scrolled out of the listbox can no longer bleed onto the page below.
  const listbox = page.getByRole("listbox");
  await expect(listbox).toHaveScreenshot("search-open.png", {
    animations: "disabled",
    mask: [
      listbox.locator(".font-medium"),
      listbox.locator(".text-caption"),
    ],
  });
});
