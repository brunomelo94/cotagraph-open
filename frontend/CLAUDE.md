# Frontend — Agent Rules

React 19 + Vite + TypeScript + Tailwind CSS + Cytoscape.js + Recharts + TanStack Query +
react-router-dom.

---

## Framework and Library Docs

**Mandatory:** Before writing code that uses any library or framework, use context7 MCP to fetch current documentation. Your training data may not match the versions in use.

```
mcp__plugin_context7_context7__resolve-library-id  →  mcp__plugin_context7_context7__query-docs
```

Use context7 for: React, Vite, Cytoscape.js, TanStack Query, react-router-dom, Tailwind CSS,
Recharts.

---

## Language Rule

- Code, comments, commit messages: **English**
- User-facing text (labels, headings, error messages): **Portuguese**

---

## Running the App

- The frontend runs **outside Docker**: `npm run dev` (port 3000). It is not one of the
  `docker-compose.yml` services.

---

## Known Trap: Stray Compiled JS Shadows TSX

Stray compiled `.js`/`.js.map` files can end up sitting in `src/` next to their `.tsx` source
(e.g. left over from a misconfigured build). Node/Vite resolution will silently prefer the `.js`
file over the `.tsx` file with the same name. These stray files are gitignored, so they won't show
up in `git status`.

**If an edit to a `.tsx` file appears to have no effect at runtime, check for a shadowing `.js` or
`.js.map` file next to it and delete it.**

---

## Third-party skills (not included in this public copy) — project rules win

- `tanstack-query-best-practices` (community, v5): use for query/mutation patterns. **Overrides:** loading/empty/not-found/failure UI always goes through `components/ds/QueryState.tsx`; the global retry rule skips HTTP 404 (`main.tsx`); query keys follow existing per-page conventions.
- `vercel-react-best-practices` (official Vercel): use the re-render/rendering/JS/bundle rules. **Skip** `server-*`, `rendering-hydration-*`, `client-swr-dedup` (we use TanStack Query) and `next/dynamic` (use `React.lazy`): client-only Vite SPA (ADR-004).
- Design and UI rules come from ADR-016 and `docs/architecture/frontend_components.md` (shadcn on **Radix**, Arquivo tokens) — not from generic Tailwind/shadcn skills.
