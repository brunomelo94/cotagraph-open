---
id: adr-032-legislator-cpf-mask-hash
title: "ADR-032: Keyed Hash of Legislators' Visible CPF Digits for QSA Homonymy Disambiguation"
type: adr
status: decided
tags: [data-v2, identity, privacy, lgpd, cpf, qsa, homonymy, security]
related: [adr-018-person-mandate-author-identity, adr-028-rfb-registry-enrichment-and-qsa-privacy, data/data_quality, architecture/database_schema]
created: 2026-11-28
summary: "Stores a keyed HMAC-SHA256 digest of each legislator's six visible middle CPF digits and normalised civil name on person.cpf_mask_hash (migration 021), keyed by the local environment secret CPF_MASK_HMAC_KEY (never committed, never sent to PostgreSQL or the public API). Populated by camara_identity_loader (NULL for Senado-only persons, whose API does not publish CPFs) and matched in Python against supplier_partner.partner_document (***dddddd**) to automate homonymy disambiguation without ever storing, logging, or printing raw CPF digits."
---

# ADR-032: Keyed Hash of Legislators' Visible CPF Digits for QSA Homonymy Disambiguation

## Status

Decided — 2026-11-28. Maintainer decision: store a keyed hash of legislators' six visible middle CPF digits (rather than raw digits) to automate homonymy disambiguation between legislators and company partners in the Receita Federal QSA (`supplier_partner`), with LGPD controls. Builds on ADR-018 (person identity) and ADR-028 (RFB QSA privacy); does not supersede or modify either. Scope of this ADR covers the schema, the legislator loader step, and the internal matching function; new public indicators, UI badges, and case investigations are out of scope.

## Context

When checking whether a parliamentarian's parliamentary allowance (*cota parlamentar*, `quota_expense`) paid a company in which a homonymous natural person appears as a partner in the Receita Federal's *Quadro de Sócios e Administradores* (`supplier_partner`, Q12 / pilot #2), matching on normalised civil name alone (`person.civil_name_norm = supplier_partner.partner_name_norm`) cannot distinguish a true cadastral match from a pure homonym.

A manual check on a small sample (2026-11-20) showed that name-only matching cannot separate homonyms, and that the six visible middle CPF digits can:

- Cross-checking the six middle digits published in the Receita Federal QSA mask (`***dddddd**`, positions 4–9 of the 11-digit CPF) against the full CPF published by the Câmara dos Deputados Open Data API (`/api/v2/deputados/{id}`) told true matches apart from a real homonym who shared a full civil name but carried different middle digits.
- The probability of two unrelated homonyms sharing a full civil name and the same six middle digits is on the order of $10^{-6}$, making the composite key `(normalised civil name, 6 middle CPF digits)` an effective, reversible disambiguator between pure homonymy and a cadastral link.
- Today, `person.cpf_hash` (migration 009, ADR-018) stores an unsalted SHA-256 digest of all 11 CPF digits. That hash cannot be compared against `supplier_partner.partner_document`, which stores only the Receita Federal's mask `***dddddd**` (ADR-028 §5).
- The Senado Federal Open Data API does not publish senators' CPFs; this mechanism applies only to legislators whose official house API publishes a CPF (Câmara deputies, including senators who previously sat in the Câmara).

## Purpose

Enable automated, programmatic homonymy disambiguation between `person` rows (legislators) and natural-person rows in `supplier_partner` (`partner_kind = 'natural_person'`, `partner_document ~ '^\*\*\*[0-9]{6}\*\*$'`) for future approved CC-4 indicators, without fetching the Câmara API ad hoc on every check and without storing raw CPF digits in PostgreSQL.

## Legal Basis and LGPD Reasoning

Processing follows Brazil's *Lei Geral de Proteção de Dados* (Lei nº 13.709/2018) and open-data transparency rules (Lei nº 12.527/2011 — LAI; Decreto nº 8.777/2016; CGU/AGU Parecer nº 00006/2025):

1. **Manifestly public data of public officeholders (LGPD art. 7º, §4º) and public-interest transparency (art. 7º, IX):** Both inputs are already published in official federal open-data sources for public accountability — the Câmara dos Deputados Open Data API publishes deputies' CPFs alongside their parliamentary profiles, and the Receita Federal publishes the masked CPF (`***dddddd**`) of company partners in the monthly *Dados Abertos do CNPJ*. Processing is restricted strictly to elected federal legislators in `person`; it is **never** applied to private citizens, staffers, passengers, or `individual_aggregate` payees.
2. **Purpose limitation and data minimisation (LGPD art. 6º, I and III):** The sole purpose is settling homonyms between a legislator and a company partner. Storing raw middle digits is unnecessary when a keyed one-way digest answers equality checks identically. No full CPF is ever persisted, and the digest is never used to reconstruct, unmask, or complete any masked CPF in `supplier_partner`.
3. **Security and privacy by design (LGPD art. 46):** A six-digit substring has only $10^6$ possible values; an unsalted hash would be trivially reversible by offline enumeration. Using HMAC-SHA256 keyed by a local secret (`CPF_MASK_HMAC_KEY`) and bound to the legislator's normalised civil name makes the stored value opaque to anyone holding only a database dump or backup, prevents cross-person correlation across unrelated individuals who happen to share middle digits, and enforces zero logging or printing of digits.
4. **Non-accusatory and reversible semantics:** A hash match establishes only *confirmado por cotejo* (two independent official records agree on civil name and the six visible CPF digits). It does **not** establish wrongdoing or temporal overlap — `supplier_partner` holds only a point-in-time QSA snapshot without historical entry/exit records, so timeline checks and primary documentary corroboration remain mandatory before any claim.

## Decision

### 1. What is stored (`person.cpf_mask_hash`, migration 021)

Migration `021` adds one nullable column to `person` (owned by the **Identity** bounded context, `architecture/domain_model.md`):

- Column: `person.cpf_mask_hash CHAR(64)` (nullable; `NULL` for Senado-only persons and whenever `CPF_MASK_HMAC_KEY` is not configured).
- Integrity constraint: `CONSTRAINT ck_person_cpf_mask_hash CHECK (cpf_mask_hash ~ '^[0-9a-f]{64}$')` — refuses raw digits, masked strings, or malformed values at the database boundary.
- Index: `CREATE INDEX idx_person_cpf_mask_hash ON person (cpf_mask_hash) WHERE cpf_mask_hash IS NOT NULL` (partial B-tree index; **not** `UNIQUE`, because unlike an 11-digit CPF, two distinct humans could theoretically share both a civil name and the same six middle digits).

The stored value is the 64-character lowercase hexadecimal HMAC-SHA256 digest of a domain-separated UTF-8 message binding the six visible middle digits and the normalised civil name:

```text
payload = "cotagraph:cpf_mask:v1\x1f" || middle6 || "\x1f" || civil_name_norm
cpf_mask_hash = hex(HMAC-SHA256(key = UTF-8(CPF_MASK_HMAC_KEY), msg = payload))
```

Where:

- `middle6` is positions 4–9 (`digits[3:9]`, 0-indexed) of the 11-digit CPF published by the Câmara API (excluding all-zero `00000000000`), matching the six digits inside the Receita Federal's `***dddddd**` mask;
- `civil_name_norm` is `normalize.normalize_civil_name(nomeCivil)` (accent-free, uppercase, punctuation-free, single-spaced — the same normalisation already stored in `person.civil_name_norm` and `supplier_partner.partner_name_norm`);
- `\x1f` (ASCII Unit Separator) prevents boundary ambiguity between fields, and `cotagraph:cpf_mask:v1` provides explicit domain and version separation.

### 2. Why raw digits are never stored

Storing even the six visible middle digits in plaintext on `person` would persist a CPF-derived quasi-identifier in PostgreSQL tables, dumps, and backups where any query or export against `person` could inadvertently leak it, increasing re-identification and bulk-scraping risk. The keyed HMAC satisfies the exact same automated equality check against `supplier_partner.partner_document` while ensuring that database rows and backups reveal zero CPF digits without the runtime secret. This upholds LGPD art. 6º, III (minimisation) and extends the project's "no raw CPF digits stored anywhere" rule (`data/data_quality.md` § B1).

### 3. Where the secret lives (`CPF_MASK_HMAC_KEY`)

- The HMAC key lives **exclusively in the runtime environment** as `CPF_MASK_HMAC_KEY` (minimum 16 bytes; recommended 32 cryptographically random bytes generated with `openssl rand -hex 32`).
- Locally, the operator sets `CPF_MASK_HMAC_KEY` in `.env` (gitignored); `.env.example` declares only an empty placeholder with generation instructions. The secret is **never** committed to git, **never** logged or included in exception messages, **never** sent to PostgreSQL in SQL statements (so it cannot appear in `pg_stat_activity` or slow-query logs), and **never** provided to the public FastAPI backend or frontend.
- When `CPF_MASK_HMAC_KEY` is unset or empty, identity loading continues normally without error: `cpf_mask_hash` is left `NULL` for new rows and any previously stored `cpf_mask_hash` is preserved. When `CPF_MASK_HMAC_KEY` is set but shorter than 16 bytes (or whitespace-only), the loader and matcher fail loudly (`ValueError`) rather than computing a weak digest.

### 4. Loader step (`camara_identity_loader` + `identity_resolution`)

- `pipelines/cpf_mask.py` is the single home for secret validation, HMAC computation from a raw 11-digit CPF (`cpf_mask_hash_from_cpf`), HMAC computation from a Receita Federal masked document (`cpf_mask_hash_from_masked_doc`), single-pair constant-time comparison (`matches_partner_document`), and database matching (`match_legislator_partners`).
- In `camara_identity_loader.redact_deputy_detail`, the raw `cpf` field is popped immediately upon receipt from `/api/v2/deputados/{id}` before anything is cached to `ingestion/.cache/http` or returned. When `CPF_MASK_HMAC_KEY` is set, `redact_deputy_detail` computes both `cpf_hash` (ADR-018) and `cpf_mask_hash` (using the deputy's civil name) before discarding `cpf`. Raw CPFs and middle digits never touch disk cache, logs, stdout, or exception messages.
- In `identity_resolution`, `upsert_people` writes `cpf_mask_hash` on person creation and updates `person.cpf_mask_hash` when a non-null digest differs from the stored value (supporting both backfill and key rotation without moving `person_identity` links). When `sp.cpf_mask_hash` is `None` (e.g., `senado_identity_loader`, or `camara_identity_loader` run without a key), an existing `person.cpf_mask_hash` is preserved untouched.
- **Backfill and key rotation:** existing `.cache/http` files written before this ADR already had `cpf` stripped. `camara_identity_loader` counts deputies that have `cpf_hash` but lack `cpf_mask_hash` when a key is configured (`cpf_mask_hash_missing_in_cache`) and provides `--refresh-cpf-mask` to re-fetch `/deputados/{id}` fresh from the Câmara API (still stripping raw `cpf` before caching/returning) to backfill or rotate hashes after changing `CPF_MASK_HMAC_KEY`.

### 5. Matching function (`pipelines.cpf_mask.match_legislator_partners`)

- Matching runs in Python against PostgreSQL (never via in-DB `pgcrypto` HMAC, so `CPF_MASK_HMAC_KEY` never leaves the Python process).
- `match_legislator_partners(conn, secret, *, person_id=None, supplier_id=None, snapshot=None, include_mismatches=False, include_unverified=False)` joins `person` to `supplier_partner` on `partner_name_norm = civil_name_norm` with `partner_kind = 'natural_person'`, computes `cpf_mask_hash_from_masked_doc(partner_document, partner_name_norm, secret)` in memory, and compares against `person.cpf_mask_hash` with `hmac.compare_digest`.
- Each candidate pair is classified as:
  - `matched` — both `person.cpf_mask_hash` and `supplier_partner.partner_document` are present and their keyed digests match in constant time;
  - `mismatch` — both are present and their digests differ (refutes homonymy);
  - `unverified` — either `person.cpf_mask_hash` is `NULL` (e.g. a Senado-only senator) or `supplier_partner.partner_document` is `NULL`.
- The returned `LegislatorPartnerMatch` record carries only non-PII identifiers and metadata (`person_id`, `civil_name_norm`, `display_name`, `supplier_id`, `supplier_partner_id`, `qualification`, `entry_date`, `snapshot`, `status`). It **never** includes `partner_document`, middle digits, raw CPF, or the hash itself, so callers cannot accidentally log or print CPF digits.

### 6. Retention

- `person.cpf_mask_hash` has the same lifecycle as the `person` row in the database.
- Because the column is derived and optional, it can be cleared at any time (`UPDATE person SET cpf_mask_hash = NULL`) without breaking any API endpoint, read-model materialised view, graph projection, or fact table.
- Destroying or rotating `CPF_MASK_HMAC_KEY` cryptographically invalidates all previously stored digests against any future QSA comparison.
- Raw CPFs from the Câmara API are never persisted; they live in Python memory only for the duration of `redact_deputy_detail` and are discarded before cache writes or database calls.

### 7. Who can query

- `person.cpf_mask_hash` (alongside `person.cpf_hash`) is **internal-only**, accessible only to the database operator and private ingestion code running with `CPF_MASK_HMAC_KEY`.
- It is **never** selected by any FastAPI query module (`backend/app/queries/*`), **never** returned by any HTTP endpoint, **never** included in `person_current_mandate`, `person_totals`, `indicator_*` views, CSV/XLSX exports, `llms.txt`, or the Neo4j graph projection.
- When a restricted public or read-only database role is introduced (e.g. Stage 2 Supabase deployment), `SELECT` privilege on `person.cpf_mask_hash` and `person.cpf_hash` must be withheld from that role (via column-level grants or view-only access), and `CPF_MASK_HMAC_KEY` must not be configured in the public serving runtime.

## Consequences

- Homonymy disambiguation between Câmara deputies and RFB QSA natural-person partners can be run deterministically and offline once `camara_identity_loader` has populated `person.cpf_mask_hash` under `CPF_MASK_HMAC_KEY`, without storing or logging any CPF digits.
- Senado-only senators remain `NULL` (`status = "unverified"`) because the Senado API publishes no CPF; homonyms involving Senado-only senators still require independent primary corroboration.
- Rotating `CPF_MASK_HMAC_KEY` requires re-running `camara_identity_loader --refresh-cpf-mask` (~2,000 Câmara detail calls at ≤ 10 req/s, ~4–5 minutes) so stored digests match the new key.
- Existing tests and workflows that do not set `CPF_MASK_HMAC_KEY` continue unchanged with zero regressions.
- Future public indicators or UI badges that consume this match remain a separate decision (out of scope here) and must respect ADR-024's neutral vocabulary and disclaimer rules as well as QSA snapshot timeline limits.

## Alternatives Rejected

- **Storing the six raw middle digits on `person`.** Violates data minimisation (LGPD art. 6º, III) and exposes a CPF-derived quasi-identifier in backups, dumps, and ad-hoc queries when a keyed hash provides the exact same matching capability.
- **Unsalted SHA-256 of the six middle digits (or middle digits + name).** The six-digit space has only $10^6$ values; without a secret key, anyone with a database dump can brute-force every legislator's six middle digits in milliseconds.
- **Keyed HMAC of the six middle digits alone (without normalised civil name).** Allows correlating two unrelated people who happen to share the same six middle digits; binding `civil_name_norm` scopes each digest strictly to one `(name, middle6)` pair.
- **In-database HMAC via PostgreSQL `pgcrypto`.** Requires sending `CPF_MASK_HMAC_KEY` over the database connection inside SQL queries (risking capture in `pg_stat_activity`, `pg_stat_statements`, or slow-query logs) and introduces an extra PostgreSQL extension dependency.
- **Separate `person_cpf_mask` table.** Adds a join and extra cleanup/guard surface for a 1:1 attribute that belongs directly beside `person.cpf_hash` in the Identity context; PostgreSQL column-level privileges and view-based backend reads already isolate `person.cpf_mask_hash` from public serving.
