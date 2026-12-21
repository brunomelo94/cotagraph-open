---
id: infra-free-tier-stack
title: "Free-Tier Cloud Stack — Services, Limits, Upgrade Paths"
type: infrastructure
status: decided
tags: [infrastructure, free-tier, cloud, vercel, cloud-run, supabase, neo4j]
related: [architecture/adr/ADR-008-free-tier-cloud, infrastructure/deployment]
created: 2026-04-07
updated: 2026-11-12
summary: "Planned production stack on free tiers (ADR-008): Vercel + Cloud Run + Supabase + AuraDB Free. Hard constraint: $0/month. Includes limits, measured graph usage, and upgrade paths. Not deployed yet."
---

# Free-Tier Cloud Stack

**Hard constraint:** $0/month (repo-root `CLAUDE.md`). This stack is decided
(ADR-008) but **not deployed** — nothing runs in the cloud yet; see
`context/status.md`. Any change of provider (e.g. Render for the backend,
which ADR-008 rejects) needs a new ADR that supersedes ADR-008.

## Services

| Component | Service | Free Limit | Region |
| --- | --- | --- | --- |
| Frontend hosting | Vercel Hobby | 100GB bandwidth/mo, **non-commercial use only** | Global CDN |
| Backend API | Google Cloud Run | 2M req/mo, 360K GB-seconds | us-east1 |
| PostgreSQL | Supabase | 500MB, **pauses after 7 days inactivity** | sa-east-1 (São Paulo) |
| Neo4j (graph) | Neo4j AuraDB Free | **200K nodes+relationships combined** | us-east-1 |
| ~~Elasticsearch~~ | ~~Bonsai.io~~ | — | Not needed: search runs on PostgreSQL `pg_trgm` (ADR-014) |
| CI/CD | GitHub Actions | 2,000 min/month (private repo) | — |
| Container registry | GHCR | Free for public repos | — |

---

## Critical Limits to Monitor

### Neo4j AuraDB Free — 200K combined nodes+relationships

**Measured usage (local data, Overhaul Phase 0/1 — see `context/status.md`):
172,623 of 200,000 (86.3%, 27,377 headroom), measured 2026-10-06 after the CEAP refresh.** The
original 2026-04 estimate (Deputy/Party/State/Municipality/Beneficiary
nodes, 46,973 total) is obsolete:

- That measurement was of the legacy `:Deputy` / `:Beneficiary` graph, removed in
  P3-7. The deployed graph is the v2 projection under the `free_tier` profile
  (ADR-022): CC-2 eligible suppliers only, a rolling latest-year window, and a
  190,000 budget **enforced in code** — `v2_graph_loader` computes the exact
  projection first and refuses above it without touching Neo4j. Measured
  `free_tier` sizes: `architecture/graph_schema.md` (2025: 96,283; 2026 window:
  85,886 with 2020–2026 loaded, measured 2026-11-11).

**Risk:** Real. Each new CEAP year or amendment load adds shared suppliers
and edges; re-measure (`MATCH (n) RETURN count(n)` + `MATCH ()-[r]->()
RETURN count(r)`) after every load before relying on AuraDB Free.

### Supabase — 500MB PostgreSQL (pauses after 7 days inactivity)

**Estimated usage (2026-04, obsolete):** ~50–100MB for the original amendments tables. The database now holds the v2 tables (2020–2026 amendments, 2020–2026 quota of both houses) plus the read-model materialised views and trigram indexes; the legacy tables (including 885,112 CEAP rows as of 2026-10-06) are dropped by migration 014 (P3-7). Its size against the 500MB limit has not been measured against the deployed database (locally 1,118 MB for the full range, see `data/data_freshness_2026-11.md`) — do so before Build Phase 5. The Receita Federal registry + QSA tables (migration 018, ADR-028) add an estimated 100–150 MB (≈ 105 k registry rows, 250–350 k partner rows; *unmeasured until the first real `make rfb`*, which should record `pg_total_relation_size` of the three tables in `context/status.md`); `enrichment.partners: false` in `ingestion/profiles.yaml` skips the partner table for a size-limited deployment.
**Risk:** The pause-after-inactivity policy means the API goes cold if nobody visits for a week. A daily GitHub Actions keepalive cron (~1 min/month) solves this. See `process/version_strategy.md` for the keepalive workflow.


### Vercel Hobby — Non-commercial use only

**Risk:** If Cotagraph becomes a public-facing transparency tool used by journalists, this may violate the non-commercial clause. Upgrade path: Vercel Pro ($20/month) or migrate to Cloudflare Pages (free, no commercial restriction).

### GitHub Actions — 2,000 min/month

**Equivalent to:** ~67 CI runs of 30 minutes each, plus weekly ETL cron + daily keepalive.  
**Risk:** Low if path filters are configured correctly (only run backend tests on backend changes).

---

## Upgrade Paths

| Service | Trigger | Upgrade |
| --- | --- | --- |
| Neo4j AuraDB | Hit 200K combined | Tighten the shared-supplier rule first (ADR-013); then AuraDB Professional ($65/month) or Railway self-hosted |
| Supabase | Hit 500MB or need no-pause | Supabase Pro ($25/month) or migrate to Neon.tech |
| Cloud Run | Need more memory/CPU | Cloud Run min-instances=1 (~$5/month) |
| GitHub Actions | Hit 2K min/month | Upgrade to GitHub Team or self-hosted runner |

---

## What We Deliberately Rejected

| Option | Why rejected |
| --- | --- |
| Heroku | No free tier since 2022 |
| Render (backend) | Free tier sleeps after 15 min — bad for an API |
| AWS Lambda | Poor fit for FastAPI connection pools; cold starts |
| Fly.io (for Neo4j) | 256MB free RAM — Neo4j needs 512MB minimum |
| Railway | $5/month credit — good fallback if Cloud Run setup fails |
| PlanetScale | MySQL, not PostgreSQL |
