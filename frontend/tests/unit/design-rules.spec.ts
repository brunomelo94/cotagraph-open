import { test, expect } from "@playwright/test";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { checkSource } from "../helpers/design-rules";

test("checker flags each rule", () => {
  const bad = [
    'export const A = () => <div className="bg-slate-50 text-white">x</div>;',
    'const c = "#f97316";',
    '<span className="text-[13px]">x</span>',
    '<mark className="bg-indicator">x</mark>',
    'const x = cssVar("on-indicator");',
  ].join("\n");
  const rules = checkSource("src/pages/Bad.tsx", bad).map((v) => v.rule);
  expect(rules).toEqual(["palette", "hex", "arbitrary-text", "indicator", "indicator"]);
});

test("checker accepts tokens, legacy pragma and allowed indicator files", () => {
  const good = '<div className="bg-surface text-ink border-rule text-muted-foreground">x</div>';
  expect(checkSource("src/pages/Good.tsx", good)).toEqual([]);
  expect(checkSource("src/pages/Old.tsx", "// ds-legacy\n<div className=\"bg-slate-50\"/>")).toEqual([]);
  expect(checkSource("src/components/ds/Indicator.tsx", '<mark className="bg-indicator"/>')).toEqual([]);
  expect(checkSource("src/components/ui/button.tsx", '<b className="bg-white"/>')).toEqual([]);
});

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    return statSync(p).isDirectory() ? walk(p) : p.endsWith(".tsx") || p.endsWith(".ts") ? [p] : [];
  });
}

test("src/ follows the design rules", () => {
  const root = process.cwd();
  const files = [...walk(join(root, "src", "pages")), ...walk(join(root, "src", "components"))];
  const violations = files.flatMap((f) =>
    checkSource(relative(root, f).split(sep).join("/"), readFileSync(f, "utf8"))
  );
  expect(violations, JSON.stringify(violations, null, 2)).toEqual([]);
});
