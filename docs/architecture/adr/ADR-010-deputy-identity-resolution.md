---
id: adr-010-deputy-identity-resolution
title: "ADR-010: Canonical Deputy Identity — Migrate Amendment Author IDs to Câmara IDs"
type: adr
status: superseded
tags: [data-quality, identity-resolution, migration, ingestion, neo4j, postgresql, phase4]
related: [adr-007-ingestion-separation, adr-001-neo4j, adr-002-postgresql, adr-011-deputy-identity-match-key-errata, adr-012-accent-insensitive-identity]
created: 2026-07-06
updated: 2026-10-27
summary: "The same parliamentarian is stored as two Deputy rows because the amendments loader wrote SIOP author IDs into camara_id while the CEAP loader wrote real Câmara IDs. Adopt the real Câmara ID as canonical and migrate amendment rows (PostgreSQL + Neo4j) onto it via a unique name+UF match. Fix the amendments loader to resolve author→Câmara ID at load time."
---

# ADR-010: Canonical Deputy Identity — Migrate Amendment Author IDs to Câmara IDs

## Status

Superseded by ADR-018 (2026-10-07).

Decided — 2026-07-06

Partially superseded by ADR-011 (the "Rationale" bullet on `name + UF`, the
match-key text in Decision clause 5, and the "unique name+UF match" phrase in
this document's frontmatter `summary:` field only; all other content below
remains in force).

Partially superseded by ADR-012 (match key only).

## Context

After the self-sufficient CEAP loader (commit `844e713`) began seeding deputies
from the CEAP ZIP, the `deputies` table grew from ~799 to 1,688 rows and the UI
started showing what look like **duplicate parliamentarians** — the same person
appears twice: once in UPPER CASE with amendment totals and once in Title Case
with amendment total R$ 0 (and vice-versa for CEAP).

Root cause, confirmed by SQL:

- The **amendments** loader stored the **SIOP amendment-author ID** in
  `deputies.camara_id` (IDs ≤ 9229).
- The **CEAP** loader stored the **real Câmara deputy ID** (IDs ≥ 62881).
- The two ID spaces are **completely disjoint** (0 shared IDs), but **533 names
  coincide** — the same real person, keyed twice.

This is an identity-resolution problem, not a display bug. Amendment queries and
CEAP queries both filter by `deputy_camara_id`, so with two IDs per person no
single deputy page ever shows both amendment and CEAP data, and the deputies
list is polluted with zero-value rows.

### Match-quality analysis (basis for the decision)

Comparing the amendment-ID rows (≤ 9229) against the CEAP-ID rows (≥ 62881),
using `upper(name)`:

| Match key | Amendment rows matched | Verdict |
| --- | --- | --- |
| name only | 535 | 534 map to a **unique** CEAP deputy; 1 maps to >1 (homonym) |
| name + party + UF | 383 | too strict — both party and UF are unreliable |
| name + UF | 530 | **rejected** — UF is not the deputy's UF (see below) |
| no name match at all | 263 | senators / ex-deputies — legitimately distinct |

**Why party and UF cannot be trusted as match keys:**

- **Party is unstable** — parliamentarians switch party between the amendment
  period and the CEAP period, and datasets use label variants (`REP`/`REPUBLICANOS`,
  `PODE`/`PODEMOS`).
- **UF is corrupted on the amendment side.** The amendments loader
  (`amendments_loader.py`, `load_postgres`) writes the *beneficiary's* UF into
  `deputies.state` (`"state": r["uf"]` — the CSV has no deputy UF). It happens to
  equal the deputy's real UF often (pork-barrel to home state), which is why
  `name + UF` *appeared* to give 530 clean matches — but it is coincidental. Real
  counter-example: `BIA KICIS` is PL/**DF**, yet her amendment row shows UF `SP`
  (a beneficiary's state), so `name + UF` would wrongly **fail** to merge her, and
  could in principle merge a same-name person from a different real state.

**Adopted key — strict 1:1 by name.** Federal parliamentarian names are nearly
unique nationally: **534** amendment names map to exactly one CEAP deputy, and
only **1** name is a genuine homonym (maps to >1 CEAP deputy). Auto-merge only
names that are unique on **both** sides (~530 strict 1:1 pairs). This merges
`BIA KICIS` correctly and cannot fuse two distinct people.

- The **1** CEAP-side homonym and the handful of names repeated on the amendment
  side (5) fall into a **manual-review** bucket — not auto-merged.
- The **263** no-match rows (senators — Jayme Campos, Davi Alcolumbre, Randolfe
  Rodrigues, Rodrigo Pacheco) are **left as-is**: real, distinct entities with
  amendments but no Câmara CEAP.

> **Separate pre-existing bug surfaced here:** amendment-side `deputies.state`
> holds a beneficiary UF, not the deputy's UF. After migration the merged rows
> inherit the correct CEAP-side UF; the 263 unmerged (senators) keep the wrong
> value. Fixing senator UF is out of scope for this ADR (tracked as a follow-up).

## Decision

1. **Canonical identity = the real Câmara deputy ID** (the CEAP-side ID, ≥ 62881).
   It is the live, authoritative identifier from the Câmara dos Deputados API.

2. **Match rule = strict 1:1 by `upper(name)`.** Auto-merge only names that are
   unique on both the amendment side and the CEAP side (~530 pairs). Do **not**
   use party or state as match keys — both are unreliable (see analysis). Names
   that are ambiguous on either side (~1 CEAP homonym + up to 5 amendment-side
   repeats) go to a manual-review bucket and are left untouched.

3. **Migrate the ~530 confident matches** (PostgreSQL **and** Neo4j):
   - PostgreSQL: repoint `amendments.deputy_camara_id` from the SIOP ID to the
     Câmara ID, then delete the now-orphan SIOP `deputies` row. Preserve the
     amendment-side name variant in the canonical row's `name_aliases`.
   - Neo4j: for each pair, move the SIOP `:Deputy` node's amendment relationships
     onto the canonical Câmara `:Deputy` node, then delete the SIOP node.
   - The canonical row keeps the CEAP-side party/state (the live Câmara values).

4. **Leave unmatched rows untouched** — the 263 no-match (senators/ex-deputies)
   and the ~5 UF-conflict homonyms remain as independent rows.

5. **Fix the amendments loader** to resolve author → Câmara ID at load time
   (same `name + UF` rule against the `deputies` table, falling back to the SIOP
   ID only when no Câmara match exists). Without this, the next scheduled
   amendments load re-creates the duplicates this migration removes.

## Rationale

- **Real Câmara ID is authoritative and future-proof** — it is what the CEAP
  API, deputy photos, and any future Câmara enrichment are keyed on. Choosing the
  SIOP ID as canonical would strand us from the live source.
- **`name + UF` is provably safe here** — 0 ambiguity on real data; party is
  demonstrably unstable and would wrongly split ~150 real matches.
- **Repoint-and-delete keeps existing queries unchanged** — the API, graph, and
  frontend continue to filter by a single `deputy_camara_id`; no query rewrite is
  needed (unlike a query-time dedup approach).
- **Fail safe, not merge-happy** — anything not matched exactly is left alone, so
  the migration can never fuse two different people.

## Alternatives Considered

| Option | Rejected because |
| --- | --- |
| Query-time dedup (keep both rows, resolve in every endpoint) | Reversible but spreads a name-matching join across list/detail/amendments/ceap/graph endpoints; leaves the underlying data dirty and every future query paying the join |
| Match on name + party (+UF) | Party is unstable (switching + label variants) and amendment-side UF is a beneficiary UF, not the deputy's; would wrongly fail ~150 real matches |
| Match on name + UF | Amendment-side UF is corrupted (beneficiary-derived); false negatives (BIA KICIS) and possible false positives |
| Interim: collapse duplicates only in the `/deputies` list | Stops the "broken list" look but detail pages still show half the data; does not fix the root cause |

## Consequences

- **One-way data migration.** Take a `pg_dump` (and note Neo4j is reconstructable
  from PostgreSQL via re-ingest) before executing against real data.
- **The amendments loader must be updated** (consequence #5) or duplicates return
  on the next daily cron. This ADR is not complete until the loader is fixed.
- ~530 duplicate rows collapse; the deputies count drops accordingly (~1,688 →
  ~1,158). Deputy detail pages for merged deputies now show amendments **and**
  CEAP together.
- The manual-review bucket (~1 CEAP homonym + up to 5 amendment-side repeats)
  remains as visible duplicates — an accepted, documented residual; revisit only
  with a safe disambiguation signal (e.g. birthdate).
- Tests (real PostgreSQL + Neo4j, per ADR-009) must cover: a confident 1:1 merge,
  a no-match senator left intact, and an ambiguous/homonym name left unmerged.
