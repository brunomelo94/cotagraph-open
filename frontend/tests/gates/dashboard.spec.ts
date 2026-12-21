import { test, expect } from "@playwright/test";
import { expectGates } from "../helpers/gates";
import { PERSON_LINK } from "../helpers/source";

test("dashboard passes gates; top-10 is a linked list, not an SVG axis", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  const top = page.getByRole("region", { name: /Quem mais enviou emendas/ });
  await expect(top.locator(PERSON_LINK).first()).toBeVisible();
  await expect(top.locator("svg text")).toHaveCount(0);
  await expectGates(page);
});

test("macro timeline supports guided steps, percentage toggle, year tap and passes gates", async ({ page }) => {
  await page.goto("/");
  const card = page.getByTestId("macro-timeline-card");
  await expect(card).toBeVisible();
  await expect(card.getByTestId("timeline-svg")).toBeVisible();

  await card.getByRole("button", { name: "2 · Emendas Pix" }).click();
  await expect(card.getByTestId("timeline-narrative")).toContainText("Passo 2 de 4");

  await card.getByRole("button", { name: "Próximo →" }).click();
  await expect(card.getByTestId("timeline-narrative")).toContainText("Passo 3 de 4");

  await card.getByRole("button", { name: "Próximo →" }).click();
  await expect(card.getByTestId("timeline-narrative")).toContainText("Passo 4 de 4");
  await expect(card.getByTestId("timeline-scale-callout")).toBeVisible();

  await card.getByRole("button", { name: "Participação (%)" }).click();
  await expect(card.getByTestId("timeline-svg")).toContainText("100%");

  await card.getByTestId("timeline-svg").locator('g[role="button"]').first().click();
  await expect(card.getByTestId("timeline-year-detail")).toBeVisible();

  await card.getByRole("tab", { name: "Tabela" }).click();
  await expect(card.getByRole("table")).toBeVisible();
  await card.getByRole("tab", { name: "Gráfico" }).click();

  await expectGates(page);
});
