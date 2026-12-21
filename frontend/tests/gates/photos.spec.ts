import { test, expect } from "@playwright/test";
import { expectGates } from "../helpers/gates";
import { BROKEN_PHOTO_URL, PHOTO_URL, stubOfficialPhotos, withPhotos } from "../helpers/photos";
import { readSource } from "../helpers/source";

// Official photos (ADR-025) in every place a person is named. The photo URLs are injected into the real
// API responses and the photo hosts are stubbed, so these gates depend on neither the loaded photo data
// nor the houses' servers; they run in every viewport and colour scheme (axe, layout bounds, phone width).
test.beforeEach(async ({ page, request }) => {
  test.skip((await readSource(request)) !== "v2", "v2 only: photos live on the person model");
  await stubOfficialPhotos(page);
});

/** Photo for the 1st item, a removed (404) photo for the 2nd, none for the rest. */
const pickFirstThree = (_: unknown, i: number) => (i === 0 ? PHOTO_URL : i === 1 ? BROKEN_PHOTO_URL : null);

test("the Parlamentares list shows the photo beside the name, initials when it is missing or fails", async ({ page }) => {
  await withPhotos(page, /\/api\/v1\/people(\?|$)/, "items", pickFirstThree);
  await page.goto("/people");
  const rows = page.getByRole("table", { name: "Lista de parlamentares" }).locator("tbody tr");
  await expect(rows.first()).toBeVisible();
  const avatar = (i: number) => rows.nth(i).locator("[data-avatar]");
  await expect(avatar(0)).toHaveAttribute("data-avatar-state", "photo");
  await expect(avatar(0).locator("img")).toHaveJSProperty("complete", true);
  await expect(avatar(1)).toHaveAttribute("data-avatar-state", "initials"); // 404 -> initials
  await expect(avatar(2)).toHaveAttribute("data-avatar-state", "initials"); // no URL -> initials
  await expect(avatar(2)).toHaveAttribute("aria-hidden", "true");           // the name next to it is the label
  await page.waitForLoadState("networkidle");
  await expectGates(page);
});

test("the person page shows a larger portrait next to the title; without one it says so", async ({ page, request }) => {
  const list = (await (await request.get("/api/v1/people?limit=1")).json()) as { items: { person_id: number; name: string }[] };
  const person = list.items[0];
  await withPhotos(page, /\/api\/v1\/people\/\d+$/, null, () => PHOTO_URL);
  await page.goto(`/people/${person.person_id}`);
  const header = page.locator("h1").locator("xpath=ancestor::div[contains(@class,'border-b-[1.5px]')][1]");
  const portrait = header.locator("[data-avatar]");
  await expect(portrait).toHaveAttribute("aria-label", `Foto oficial de ${person.name}`);
  await expect(portrait.locator("img")).toHaveJSProperty("complete", true);
  await page.waitForLoadState("networkidle");
  await expectGates(page);

  await page.unroute(/\/api\/v1\/people\/\d+$/);
  await withPhotos(page, /\/api\/v1\/people\/\d+$/, null, () => null);
  await page.goto(`/people/${person.person_id}`);
  await expect(header.locator("[data-avatar]")).toHaveAttribute("aria-label", `Sem foto oficial de ${person.name}`);
  await expect(header.locator("[data-avatar]")).toHaveAttribute("data-avatar-state", "initials");
  await expectGates(page);
});

test("search results and the dashboard ranking carry the photo of the people they list", async ({ page }) => {
  await withPhotos(page, /\/api\/v1\/search/, "items", (item) => (item.type === "person" ? PHOTO_URL : null));
  await withPhotos(page, /\/api\/v1\/graph\/top-spenders/, "items", (item) => (item.node_type === "person" ? PHOTO_URL : null));
  await page.goto("/");
  await expect(page.locator("#top [data-avatar]").first()).toHaveAttribute("data-avatar-state", "photo");
  await page.waitForLoadState("networkidle");
  await expectGates(page);

  if (page.viewportSize()!.width < 1024) await page.getByRole("button", { name: "Buscar" }).click();
  await page.getByRole("combobox", { name: /Buscar/ }).fill("silva");
  const people = page.getByRole("group", { name: "Parlamentares" }).getByRole("option");
  await expect(people.first()).toBeVisible();
  await expect(people.first().locator("[data-avatar]")).toHaveAttribute("data-avatar-state", "photo");
});

test("a company's payers list shows photos for people only, names stay aligned", async ({ page }) => {
  await withPhotos(page, /\/api\/v1\/companies\/\d+\/payers/, "items", (item) => (item.person_id != null ? PHOTO_URL : null));
  await page.goto("/companies/07319323000191");
  const payers = page.getByRole("table").first();
  await expect(payers.locator("[data-avatar]").first()).toHaveAttribute("data-avatar-state", "photo");
  await page.waitForLoadState("networkidle");
  await expectGates(page);
});
