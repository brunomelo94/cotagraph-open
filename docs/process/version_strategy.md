---
id: process-version-strategy
title: "Version Strategy — Pinning, Verification, and Knowledge Gap Mitigation"
type: process
status: decided
tags: [versions, dependencies, pinning, verification, knowledge-gap, npm, pypi]
created: 2026-04-07
updated: 2026-11-17
summary: "Strategy for handling AI agent knowledge gaps on library versions and service pricing: verify with context7/official docs before building, rely on the committed lockfile, and check the installed-version reference below."
---

# Version Strategy

## The Problem

AI agents have knowledge cutoffs (typically 6-12 months behind). Libraries ship major versions, services change pricing, and free tiers get modified. An agent confidently recommending React 18 when 19.2 is current (with breaking changes) leads to bad code.

## Rules

### 1. Always Verify Before Building

Before writing code against a library, or adding/upgrading a dependency, the agent MUST:

- Fetch current docs through the context7 MCP (`resolve-library-id` → `query-docs`), as required by the repo-root `CLAUDE.md`
- Check the **installed** version (below, or `node_modules/<pkg>/package.json` / `pip show <pkg>` in the container) — write code for that version, not the newest one
- Check the official changelog for breaking changes when upgrading
- Verify free tier limits on the official pricing page (not from memory)

### 2. Version Pinning — Current Reality

The original rule was "pin exact versions, never `>=` or `^`". The repo does
**not** follow it today:

- `frontend/package.json` uses caret ranges (`^19.1`, `^6.3`, ...), but
  `frontend/package-lock.json` is committed, so `npm ci` installs exact versions.
- `backend/pyproject.toml`, `ingestion/pyproject.toml` and both Dockerfiles
  use `>=` floors with **no lockfile** — a container rebuild can pick up
  newer major versions. Adding a lockfile (e.g. `uv.lock`) or exact pins is
  the open fix if reproducibility becomes a problem.

### 3. Installed-Version Reference

**Frontend — read from `frontend/node_modules` on 2026-10-05:**

| Package | Installed | Declared |
| --- | --- | --- |
| react / react-dom | 19.2.5 | ^19.1 |
| vite | 6.4.2 | ^6.3 |
| typescript | 5.9.3 | ^5.8 |
| cytoscape | 3.33.2 | ^3.31 |
| @tanstack/react-query | 5.97.0 | ^5.74 |
| react-router-dom | 7.14.0 | ^7.5 |
| recharts | 3.8.1 | ^3.8.1 |
| d3-sankey | 0.12.3 | ^0.12.3 |
| d3-scale | 4.0.3 | ^4.0.3 |
| d3-array | 3.2.5 | ^3.2.5 |
| tailwindcss (+ @tailwindcss/vite) | 4.2.2 | ^4.2.2 |
| @playwright/test | 1.62.1 | ^1.62.1 |
| @axe-core/playwright (dev) | 4.13.0 | ^4.13.0 |
| @radix-ui/react-dialog | 1.2.0 | ^1.2.0 |
| @radix-ui/react-tabs | 1.1.22 | ^1.1.22 |
| mcr.microsoft.com/playwright (Docker) | v1.62.1-noble | v1.62.1-noble |

Also used: Radix UI primitives (select, slider, slot, dialog, tabs), lucide-react,
class-variance-authority/clsx/tailwind-merge (shadcn-style components).
**Not used** despite earlier plans: zustand, axios, react-i18next,
cytoscape-cose-bilkent, Vitest.

**Backend / ingestion — declared floors (no lockfile; containers run Python 3.13):**

| Package | Floor | Where |
| --- | --- | --- |
| fastapi | >=0.115 | backend |
| uvicorn[standard] | >=0.34 | backend |
| sqlalchemy[asyncio] | >=2.0,<2.2 (backend; 2.1.3 installed in the image on 2026-10-06) / >=2.0,<2.1 (ingestion) | backend, ingestion |
| asyncpg | >=0.30 | backend |
| psycopg2-binary | >=2.9 | backend image (Alembic), ingestion |
| neo4j | >=6.4.1 (6.4.1 installed in the images on 2026-11-07; avoids 6.4.0 pool acquisition hang) | backend, ingestion |
| pydantic-settings | >=2.7 | backend |
| alembic | >=1.14 | backend |
| httpx | >=0.28 / >=0.27 | backend / ingestion |
| pyyaml | >=6 | ingestion |
| pytest, pytest-asyncio | >=8.0, >=0.25 | installed by both the backend image and the ingestion image (also the backend `test` extra) |
| pandas | >=2.2 | backend image and backend `test` extra (for download spreadsheet tests, ADR-026) |
| openpyxl | ==3.1.5 | backend (write-only indicator .xlsx downloads, ADR-027) |

**Not used** despite earlier plans: rapidfuzz, testcontainers.

### 4. Free Tier Registry (Last Verified)

**Last verified: 2026-04-07**

| Service | Free Limit (verified) | Key Changes from Initial Docs |
| --- | --- | --- |
| Neo4j AuraDB Free | **200K nodes+relationships combined** | Was 50K/175K — INCREASED |
| Supabase Free | 500MB, **pauses after 7 days inactivity** | Was "never sleeps" — CHANGED |
| Vercel Hobby | 100GB bandwidth, **non-commercial use only** | Non-commercial restriction — NEW RISK |
| Google Cloud Run | 2M req/mo, 360K GB-sec | Slightly less memory than documented |
| GitHub Actions | 2000 min/month (private repos) | Unchanged |

### 5. React 19 Migration Notes

React 19 (released Dec 2024) has breaking changes from React 18:

- `ref` is now a regular prop on function components; `forwardRef` still works but is no longer needed (slated for deprecation)
- New `use()` hook — reads promises and context
- `useActionState` replaces `useFormState`
- Global `JSX` namespace moved to `React.JSX` — may cause TypeScript errors
- Ref callbacks may return a cleanup function; returning anything else is a TypeScript error

**Impact on our code:** prefer `ref` as a prop in new components. Existing code still uses `forwardRef` (`frontend/src/components/graph/GraphCanvas.tsx`); that is valid under React 19 and does not need churn.

### 6. Vite 8 Migration Notes (not adopted — the project is on Vite 6.4)

Vite 8 (released March 2026) ships Rolldown (Rust-based bundler). Read these before any upgrade:

- 10-30x faster builds
- Node 20.19+ or 22.12+ required
- Plugin compatibility: most Vite 5 plugins work, but verify
- Config API mostly unchanged

### 7. When to Re-Verify

- Before starting any new implementation phase
- Before adding a new dependency
- Monthly, as a maintenance task
- After any agent flags a version uncertainty

### 8. Supabase Pause Mitigation

Supabase free tier pauses after 7 days of inactivity. Options:

**Chosen (not implemented — no `.github/workflows/` exists and nothing is deployed): Keepalive cron.** Add a daily GitHub Actions cron that pings the Supabase health endpoint. Costs ~1 min/month from our 2000 budget. Simple and reliable.

```yaml
# .github/workflows/keepalive.yml
on:
  schedule:
    - cron: '0 12 * * *'    # daily at noon UTC
jobs:
  ping:
    runs-on: ubuntu-latest
    steps:
      - run: curl -sf "${{ secrets.SUPABASE_URL }}/rest/v1/" -H "apikey: ${{ secrets.SUPABASE_ANON_KEY }}" > /dev/null
```
