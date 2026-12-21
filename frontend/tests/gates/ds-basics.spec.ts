import { test, expect } from "@playwright/test";
import { expectGates } from "../helpers/gates";
import { stubOfficialPhotos } from "../helpers/photos";

test.beforeEach(async ({ page }) => {
  await page.goto("/__ds");
});

test("Money and Cnpj format pt-BR", async ({ page }) => {
  const g = page.locator('[data-gallery="basics"]');
  await expect(g.getByText("R$ 50,8 mi").first()).toBeVisible();
  await expect(g.getByText("R$ 50.805.178")).toBeVisible();
  await expect(g.getByText("07.319.323/0001-91")).toBeVisible();
});

test("QueryState distinguishes not-found from failure and retries", async ({ page }) => {
  const g = page.locator('[data-gallery="basics"]');
  await expect(g.getByRole("heading", { name: "Deputado não encontrado" })).toBeVisible();
  await expect(g.getByText("Não foi possível carregar os dados.")).toBeVisible();
  await g.getByRole("button", { name: "Tentar novamente" }).click();
  await expect(g.getByText("Dados carregados após nova tentativa")).toBeVisible();
});

test("Indicator highlights the key phrase and links the method", async ({ page }) => {
  const g = page.locator('[data-gallery="basics"]');
  await expect(g.locator("mark")).toHaveText("24% do valor das emendas");
  await expect(g.getByRole("link", { name: "Método" })).toHaveAttribute("href", "/metodo#concentracao");
});

test("Pagination announces position and moves", async ({ page }) => {
  const g = page.locator('[data-gallery="basics"]');
  await expect(g.getByText("Página 1 de 3")).toBeVisible();
  await g.getByRole("button", { name: "Próxima página" }).click();
  await expect(g.getByText("Página 2 de 3")).toBeVisible();
});

test("Avatar: photo when it loads, initials when there is no URL, it fails, or the host is not official", async ({ page }) => {
  await stubOfficialPhotos(page);
  await page.goto("/__ds");
  const g = page.locator("[data-gallery-avatars]");
  const avatars = g.locator("[data-avatar]");
  await expect(avatars).toHaveCount(7);
  // 1-3: a loadable official URL -> the photo (lazy, no referrer, fixed size so nothing shifts)
  const first = avatars.nth(0);
  await expect(first).toHaveAttribute("role", "img");
  await expect(first).toHaveAttribute("aria-label", "Foto oficial de Acácio Favacho");
  const img = first.locator("img");
  await expect(img).toHaveAttribute("loading", "lazy");
  await expect(img).toHaveAttribute("referrerpolicy", "no-referrer");
  await expect(img).toHaveAttribute("alt", "");
  await expect(avatars.nth(1)).toHaveAttribute("aria-hidden", "true");
  // 4-5: no URL -> initials, and the label says there is no photo
  await expect(avatars.nth(3)).toHaveAttribute("data-avatar-state", "initials");
  await expect(avatars.nth(3)).toHaveText("MR");
  await expect(avatars.nth(3)).toHaveAttribute("aria-label", "Sem foto oficial de Maria do Rosário");
  // 6: the URL 404s -> the broken photo is dropped, initials remain
  await expect(avatars.nth(5)).toHaveAttribute("data-avatar-state", "initials");
  await expect(avatars.nth(5).locator("img")).toHaveCount(0);
  // 7: a host that is not official never reaches an <img>
  await expect(avatars.nth(6).locator("img")).toHaveCount(0);
  await expect(avatars.nth(6)).toHaveText("HE");
  // the three sizes keep fixed boxes (sm 32, md 48, lg 96x128 on tablet and up)
  const box = async (i: number) => (await avatars.nth(i).boundingBox())!;
  expect((await box(2)).width).toBe(32);
  expect((await box(1)).width).toBe(48);
  expect((await box(1)).height).toBe(48);
  await expectGates(page);
});
