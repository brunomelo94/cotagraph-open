import { readFileSync } from "node:fs";
import type { Locator, Page } from "@playwright/test";

/** Clicks a download button and returns the file the browser saved: its name and its text (BOM kept). */
export async function clickAndRead(page: Page, button: Locator): Promise<{ name: string; text: string }> {
  const [download] = await Promise.all([page.waitForEvent("download"), button.click()]);
  const path = await download.path();
  return { name: download.suggestedFilename(), text: readFileSync(path, "utf-8") };
}

/** A canned CSV answer for `page.route`, with the headers the page reads (file name and row count). */
export function fakeCsv(rows: number) {
  const lines = ["Posição;Fornecedor", ...Array.from({ length: rows }, (_, i) => `${i + 1};Empresa ${i + 1}`)];
  return {
    status: 200,
    contentType: "text/csv; charset=utf-8",
    headers: {
      "Content-Disposition": 'attachment; filename="cotagraph_teste_2026-11-11.csv"',
      "X-Row-Count": String(rows),
    },
    body: "﻿" + lines.join("\r\n") + "\r\n",
  };
}

/** Clicks a download button and returns the file the browser saved: its name and its raw bytes. */
export async function clickAndReadBytes(page: Page, button: Locator): Promise<{ name: string; bytes: Buffer }> {
  const [download] = await Promise.all([page.waitForEvent("download"), button.click()]);
  return { name: download.suggestedFilename(), bytes: readFileSync(await download.path()) };
}

/** A canned .xlsx answer (only its first bytes are real) with the headers the page reads. */
export function fakeXlsx(rows: number) {
  return {
    status: 200,
    contentType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    headers: {
      "Content-Disposition": 'attachment; filename="cotagraph_teste_2026-11-11.xlsx"',
      "X-Row-Count": String(rows),
    },
    body: Buffer.from("PK\u0003\u0004fake"),
  };
}
