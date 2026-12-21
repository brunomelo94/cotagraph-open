export type Violation = {
  file: string;
  line: number;
  rule: "palette" | "hex" | "arbitrary-text" | "indicator";
  snippet: string;
};

const PALETTE =
  /\b(?:bg|text|border|ring|outline|fill|stroke|divide|from|via|to|shadow|decoration|placeholder)-(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose|white|black)(?:-\d{2,3})?(?:\/\d+)?\b/;
const HEX = /#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b/;
const ARBITRARY_TEXT = /\btext-\[\d+(?:\.\d+)?(?:px|rem|em)\]/;
const INDICATOR = /\b(?:bg|text|border|ring|fill|stroke|decoration)-(?:on-)?indicator\b|--(?:on-)?indicator\b|cssVar\(["'](?:on-)?indicator["']\)/;
const INDICATOR_ALLOWED = new Set([
  "src/components/ds/Indicator.tsx",
  "src/components/ds/Logo.tsx",
  "src/components/shell/TopBar.tsx",
  "src/components/graph/GraphCanvas.tsx",
]);

export function checkSource(path: string, text: string): Violation[] {
  if (path.startsWith("src/components/ui/")) return [];
  if (text.split(/\r?\n/, 1)[0].trim() === "// ds-legacy") return [];
  const out: Violation[] = [];
  text.split(/\r?\n/).forEach((lineText, i) => {
    const hit = (rule: Violation["rule"], re: RegExp) => {
      const m = lineText.match(re);
      if (m) out.push({ file: path, line: i + 1, rule, snippet: m[0] });
    };
    hit("palette", PALETTE);
    hit("hex", HEX);
    hit("arbitrary-text", ARBITRARY_TEXT);
    if (!INDICATOR_ALLOWED.has(path)) hit("indicator", INDICATOR);
  });
  return out;
}
