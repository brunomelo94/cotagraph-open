import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";

const css = readFileSync(join(process.cwd(), "src", "index.css"), "utf8");

function block(selector: string): Record<string, string> {
  const start = css.indexOf(selector + " {");
  if (start < 0) throw new Error(`selector ${selector} not found`);
  const body = css.slice(css.indexOf("{", start) + 1, css.indexOf("}", start));
  const vars: Record<string, string> = {};
  for (const m of body.matchAll(/--([\w-]+):\s*(#[0-9A-Fa-f]{6})\s*;/g)) vars[m[1]] = m[2];
  return vars;
}

function luminance(hex: string): number {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const l = c.map((x) => (x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
  return 0.2126 * l[0] + 0.7152 * l[1] + 0.0722 * l[2];
}
function ratio(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

const TEXT = ["ink", "muted-foreground", "amendment", "ceap", "success", "warning", "danger"];
const CHART_TEXT = ["chart-1", "chart-2", "chart-3", "chart-4", "chart-5", "chart-6"];
for (const [theme, selector] of [["light", ":root"], ["dark", '[data-theme="dark"]']] as const) {
  test(`${theme}: text tokens reach 4.5:1 on ground and surface`, () => {
    const t = block(selector);
    for (const fg of TEXT) {
      for (const bg of ["ground", "surface"]) {
        expect(t[fg], `--${fg} missing`).toMatch(/^#/);
        expect(ratio(t[fg], t[bg]), `${fg} on ${bg}`).toBeGreaterThanOrEqual(4.5);
      }
    }
    expect(ratio(t["on-indicator"], t["indicator"])).toBeGreaterThanOrEqual(4.5);
  });

  test(`${theme}: chart series tokens reach 4.5:1 and chart-neutral reaches 3:1 on ground and surface`, () => {
    const t = block(selector);
    for (const fg of CHART_TEXT) {
      for (const bg of ["ground", "surface"]) {
        expect(t[fg], `--${fg} missing`).toMatch(/^#/);
        expect(ratio(t[fg], t[bg]), `${fg} on ${bg}`).toBeGreaterThanOrEqual(4.5);
      }
    }
    for (const bg of ["ground", "surface"]) {
      expect(t["chart-neutral"], "--chart-neutral missing").toMatch(/^#/);
      expect(ratio(t["chart-neutral"], t[bg]), `chart-neutral on ${bg}`).toBeGreaterThanOrEqual(3.0);
    }
  });
}
