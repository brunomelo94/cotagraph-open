---
id: adr-016-design-system-and-visual-identity
title: "ADR-016: Design System on shadcn/ui + Radix with Domain Tokens, \"Arquivo\" Visual Identity, Light and Dark Themes"
type: adr
status: decided
tags: [frontend, design-system, tokens, accessibility, dark-mode, identity]
related: [adr-004-react-vite, adr-005-cytoscapejs, adr-006-search-first-ux]
created: 2026-10-05
summary: "Keep shadcn/ui (Radix primitives, pinned) and Tailwind v4 as the base; formalize semantic + domain tokens as the single color source for pages, Recharts and Cytoscape; adopt the 'Arquivo' identity (graphite, petroleum for amendments, copper for CEAP, highlighter yellow reserved for indicators; Newsreader / Atkinson Hyperlegible / JetBrains Mono); ship light and dark themes now. No other UI framework, no gov.br look."
---

# ADR-016: Design System and Visual Identity

## Status

Decided — 2026-10-05

## Context

A 2026-10-05 audit (design spec of 2026-10-05, not in the public copy;
section "Evidence") found the frontend's design system defined but unused: `index.css`
holds shadcn tokens, yet pages use ~300 raw Tailwind palette classes and zero semantic
tokens; GraphCanvas hardcodes 18 hex literals; cards, tables, pagination and
loading/error states are re-implemented per page; the orange primary fails WCAG AA
(≈2.9:1); the fixed 256px sidebar makes the app unusable on phones; Recharts axis labels
overlap on long Portuguese categories. The maintainer chose to explore a new identity,
with dark mode now, personality "data journalism + welcoming civic".

Alternatives evaluated (research report in the spec): Mantine 9, Ant Design 6 (both
require rewriting components and fight Tailwind), Catalyst / Tailwind Plus (paid, breaks
the open-source constraint), Park UI (Panda CSS, low activity), Untitled UI (second
primitive library), Tremor (slowing maintenance; useful as copy-source only), gov.br DS
(would make an independent watchdog look like an official government portal).

## Decision

1. **Base stays shadcn/ui + Tailwind v4.** Primitives come from Radix (pinned; new
   `shadcn add` calls use the Radix variant, never mixed with Base UI). Components are
   owned code under `frontend/src/components/ui/` (primitives) and
   `frontend/src/components/ds/` (project components). Tremor components may be copied
   (Apache-2.0) and re-skinned; the Tremor package is not installed.
2. **Tokens are the single source of color and type.** Semantic tokens (ground, surface,
   ink, muted, rule, success, warning, danger) and domain tokens (`amendment`, `ceap`,
   `indicator`, `on-indicator`) are CSS variables in `frontend/src/index.css`, exposed
   through `@theme`. shadcn's own variable names map onto them. Recharts and Cytoscape
   read the same variables at runtime; no hex literals in pages or graph code.
3. **Identity "Arquivo".** Graphite ink on archive-paper ground; petroleum = amendments;
   copper = CEAP; highlighter yellow = indicators **only** (a statistical fact worth
   attention, never an accusation). Type: Newsreader (headings), Atkinson Hyperlegible
   (text), JetBrains Mono (labels, money, ids, CNPJ, tabular numerals). Small radius
   (6px), hairline rules, mono uppercase labels. Every page carries "projeto independente
   e não oficial" and data sources. No party-coded color carries meaning; no gov.br
   blue, Rawline font, coat of arms or header.
4. **Light and dark themes now.** Default follows `prefers-color-scheme`; a toggle
   overrides it, persisted in `localStorage`, applied before first paint. Every text/
   ground pair must be ≥ 4.5:1 in both themes (values and ratios in the spec).
5. **Rankings and category breakdowns render as HTML `BarList`**, not SVG axes; Recharts
   is kept for time series inside a themed `ChartCard` with Chart/Table/Sources views.
6. **Quality gates are part of the design system**: axe (WCAG 2.2 AA), DOM layout lint,
   Cytoscape label-overlap check, design-rule checks (no raw palette classes, highlighter
   only in `Indicator`), token contrast test, visual baselines — see the spec.

## Consequences

- One-time migration of every page onto `components/ds/`; pages may not use raw palette
  classes or arbitrary sizes afterwards (enforced by a source check).
- Three web fonts loaded from Google Fonts (`display=swap`); acceptable at $0.
- The orange brand and Inter font are retired; `constants/colors.ts` was deleted;
  components read tokens via `cssVar` and `chartColors`.
- Dark mode doubles the token surface; the contrast test keeps it honest.
- Agents and tests can verify UI rules mechanically (token use, indicator color,
  contrast), which is the main reason for the strictness.
