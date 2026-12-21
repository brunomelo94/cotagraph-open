---
id: adr-028-rfb-registry-enrichment-and-qsa-privacy
title: "ADR-028: Receita Federal Registry Enrichment and QSA Privacy"
type: adr
status: decided
tags: [data-v2, suppliers, rfb, cnpj, qsa, privacy, lgpd, ingestion, journalism]
related: [adr-019-faithful-loads-and-data-profiles, adr-021-amendment-authors-person-house, adr-022-v2-switch-over-and-graph-projection, adr-023-amendment-convenios-and-external-links, adr-024-concentration-indicators, data/data_quality, data/data_sources]
created: 2026-11-12
summary: "Suppliers with a CNPJ are enriched from the Receita Federal's monthly open CNPJ release (company registry card + QSA partners) into supplier_registry, supplier_partner and registry_lookup (migration 018). The 7.8 GB release is streamed from the RFB's WebDAV public share one ZIP at a time and pre-filtered to the supplier universe. Enrichment never reclassifies a supplier. A natural person's CPF is stored only as the Receita's own mask (***123456**), enforced by CHECK constraints and a loader gate that rolls the load back on any 11-digit run; MEI names that embed a CPF are masked; representative, age bracket, addresses and the Simples file are not stored; partners are never matched to parliamentarians before the CC-4 composite rule. Maintainer call CC-2 option A (Q1 A, Q2 A)."
---

# ADR-028: Receita Federal Registry Enrichment and QSA Privacy

## Status

Decided — 2026-11-12. Partially superseded by ADR-030 (2026-11-20: §3 head-office identification via `identificador_matriz_filial` and own-establishment attributes). Maintainer calls of the journalism exploration: **CC-2 option A** (Receita Federal CNPJ registry
and QSA with masked CPFs), and the two calls of the implementation plan, both answered with the recommendations:
**Q1 option A** (show a natural-person partner's CPF exactly as the Receita masks it, with a note that it is the
registry's own published form) and **Q2 option A** (no automatic name matching of partners to parliamentarians in
phase B; the normalised partner name is stored and matching waits for CC-4). Implements PR B1 of the journalism
plan; PR B2 (API and company page) and PR B3 (the "início de atividade recente" indicator) read what this ADR
stores. Extends ADR-019 (faithful loads) and ADR-021 §6 (supplier classification); does not change either.

## Context

Cotagraph knows a supplier by what the paying sources publish: a CNPJ and a name. A journalist's first questions
about a supplier are answered by the Receita Federal's company registry: when the company opened, its share
capital, size and activity (CNAE), whether it is active, and who its partners are (the *Quadro de Sócios e
Administradores*, QSA). The Receita publishes all of it monthly as open data ("Dados Abertos do CNPJ").

Facts verified on 2026-11-11 against the live 2026-10 release (the plan's 2026-11-10 findings, re-checked):

- The release lives in a Nextcloud **public share** (`https://arquivos.receitafederal.gov.br/`, folders
  `Dados/Cadastros/CNPJ/YYYY-MM/`, newest `2026-10`) reachable over WebDAV with the share token as the basic-auth
  user and an empty password. The URL the exploration report quoted (`…/dados/cnpj/dados_abertos_cnpj/`) is gone.
- One month is **7.81 GB**: `Empresas0–9` 1.39 GB, `Estabelecimentos0–9` 5.42 GB (the largest ZIP is
  `Estabelecimentos0`, 2.28 GB), `Socios0–9` 0.69 GB, `Simples` 0.31 GB and six lookup ZIPs. Cotagraph needs the
  ~105 k suppliers' rows, about 1 in 1,000 of the ~60 M establishments.
- Members are header-less `;`-separated CSVs with every field quoted, in latin-1. The layout PDF the plan pointed at
  is not in the share, so the column order was verified against real lines (Empresas 7 columns, Estabelecimentos 30,
  Socios 11, lookups 2; `data/data_sources.md` § RFB lists them).
- **A natural person's CPF is published masked**, `***123456**` (the six middle digits). A **legal-entity partner's
  document is its 8-digit CNPJ root**, not the 14-digit CNPJ the plan assumed. Foreign partners carry
  `***000000**`.
- **MEI companies embed the owner's full CPF in the company name** (`razao_social`, e.g. `NAME 12345678901`). In
  the sampled partition (`Empresas9`, 17,916 companies) 11,079 names (62 %) carried a CPF run, so the registry is
  a larger CPF-leak risk than the partner list (`data/data_quality.md` § B1 already records this for supplier names).

## Decision

1. **Enrichment, never reclassification.** Three new tables (migration 018): `supplier_registry` (one row per
   supplier found in the release), `supplier_partner` (the QSA) and `registry_lookup` (the release's code
   tables: cnae, natureza, qualificacao, motivo, municipio, keyed by snapshot). `supplier.kind`,
   `canonical_name`, `legal_nature` and the aliases stay the ADR-021 classifier's; the registry is read through
   its own tables and a disagreement between the two is information, not a bug to repair. Owned by the Suppliers
   context (`architecture/domain_model.md`). Nothing enters Neo4j.
2. **The release is streamed and pre-filtered to the supplier universe.** The loader lists the share with
   `PROPFIND`, picks the newest `YYYY-MM` folder (or `--snapshot`), and processes the ZIPs **one at a time**:
   download to `ingestion/.cache/rfb/` (size checked against the listing), parse without extracting, delete.
   Only lines whose 8-character root belongs to a supplier with a CNPJ are kept (a prefix test per line;
   `csv` only on kept lines), so memory holds ~110 k keys and the disk holds at most the largest ZIP. Share URL,
   token and path are settings (`RFB_WEBDAV_URL`, `RFB_SHARE_TOKEN`, `RFB_CNPJ_PATH`) because the location has
   already moved; the token is the share's public identifier, not a secret. `Simples.zip` is never downloaded.
   The 7.8 GB release is never stored in the repository or kept after a run.
3. **One registry row per supplier; the headquarters speaks for a branch.** Company-level fields (legal name,
   legal nature, share capital, size) come from `Empresas` by root; establishment-level fields (registration
   status and date, opening date, CNAE, UF, municipality) from the supplier's own CNPJ when it is the
   headquarters (order `0001`), and from the **headquarters** of its root when the supplier's CNPJ is a branch
   (`is_headquarters = false` records which case it was). A branch opened this year must not make an old company
   look new: the opening date is the company's. A supplier whose root is absent from `Empresas` gets no row and is
   counted (`suppliers_without_registry`); nothing is invented.
4. **Data minimisation: what is not stored.** The representative (`representante_legal`, its name and
   qualification), `faixa_etaria`, trade name, addresses, phones, e-mail, `Simples` and the special-situation
   fields are never parsed into a row object, so they cannot reach a table. Stored: registry-card fields, the
   partner's name, kind, document (as below), qualification and entry date.
5. **QSA privacy (LGPD).** The partner list is stored **exactly as the Receita publishes it** and is never
   reconstructed or cross-joined to unmask a document. Legal basis: manifestly public registry data processed for
   transparency (LGPD art. 7 §4 and IX) with minimisation (art. 6). Enforced in four layers:
   - the reader keeps a natural person's or foreign partner's document only if it is exactly `***dddddd**`, a
     legal entity's only if it is 8 or 14 digits; anything else is dropped to NULL and counted
     (`partner_documents_rejected`);
   - `CHECK` constraints on `supplier_partner.partner_document` refuse anything else at the database;
   - every name (partner names **and** company legal names) goes through `mask_cpf_runs` before it is stored
     (counted as `names_cpf_masked`);
   - a **privacy gate** inside the load transaction scans every stored text column of the load's scope for an
     11-digit run or a formatted CPF and rolls the whole load back (`PrivacyGateError`, logged as an `error`
     partition, previous rows kept). A 14-digit CNPJ or a legal entity's document is not a hit.
6. **Display rule (Q1 A).** The API and the company page (B2) show a natural person's document exactly as the
   Receita masks it, with the note that it is the public registry's own published form (CPF partially hidden by
   the Receita Federal) and the snapshot month, because it lets a reader tell homonyms apart and shows nothing the
   Receita does not already publish. Exports never show masked individuals of the payment sources (unchanged,
   ADR-022 CC-2); this ADR adds no such list.
7. **No automatic person matching (Q2 A).** The only matching key Cotagraph stores is `partner_name_norm`
   (`normalize_civil_name`, the ADR-018 form). Nothing joins a partner to a parliamentarian, a staffer or a donor in
   phase B. The composite rule (normalised name **and** the CPF middle six digits, with a "homônimo a verificar"
   badge for name-only hints) belongs to CC-4 and its own ADR.
8. **Replace-by-snapshot with a scoped delete.** One `replace_partition` (source `rfb_cnpj`, key = `YYYY-MM`)
   replaces the three tables in one transaction under advisory lock `rfb_cnpj`; rows and the sum of share capital
   are reconciled and the partition is logged with the file row counts, the Last-Modified of the share folder
   (source lineage) and the privacy counters. The replace scope is "every non-sentinel row" for a real snapshot and
   "every `TEST-` row" for a sentinel one, so a test never deletes a real load. The supplier foreign keys are
   `ON DELETE CASCADE`: the rows are derived, recomputed on each load, and a supplier pruned after a fact reload
   takes them along.
9. **A profile knob for size.** `profiles.yaml` gains `enrichment.partners` (default true; committed profiles keep
   it true). `false` skips the three `Socios` ZIPs and leaves `supplier_partner` empty, for a deployment that
   cannot afford the partner table (Stage 2, Supabase's 500 MB).
10. **Layout changes fail loudly.** The files have no header and have changed before, so the reader validates the
    column count of the first line of every member and the quoted-root prefix of every line, raises
    `RfbFormatError`, and the loader writes nothing. Alphanumeric CNPJs (RFB IN 2.229, companies opened from July
    2026) are not in the supplier universe yet (`supplier.cnpj` is digits only); the prefix test is
    character-agnostic so the first alphanumeric supplier will match without a reader change, and the check
    constraints on the three tables would then need the same schema decision as `supplier.cnpj` (risk R6 of the
    plan).

## Consequences

- Phase B's API and UI (B2) and the S5 indicator (B3) have the data they need; until they land the tables are
  loaded but nothing reads them. The registry's opening date is the first exact date Cotagraph has for a company.
- A monthly run costs a 7.5 GB transient download and tens of minutes of parsing, on the maintainer's machine only;
  disk never holds more than the largest ZIP plus the part file (≈ 2.3 GB). The run is manual (`make rfb`).
- The partner table is the largest new table (an estimated 250–350 k rows); size is recorded on the first real load
  (`infrastructure/free_tier_stack.md`) and `enrichment.partners: false` is the escape hatch.
- Company legal names in `supplier_registry` can differ from `supplier.canonical_name` (the payer's spelling versus
  the registry's); both are kept.
- The CHECK constraints make a future relaxation of the mask a conscious migration, not a loader bug.

## Alternatives rejected

- **Download the release into the repository or keep it cached.** 7.8 GB per month, full of personal data, no
  purpose after the filter; a stream-and-delete loader leaves nothing.
- **Third-party CNPJ mirrors or paid APIs.** An uncontrolled dependency and licence, against the $0/month rule
  and the project's "official sources, faithful loads" principle (ADR-019).
- **Show names only, hide the masked document (Q1 B).** Safer by the smallest margin but removes the only
  published disambiguator between homonymous partners; the maintainer chose option A.
- **A surname/co-ownership hint in phase B (Q2 B).** Would pre-empt CC-4's homonym policy with the weakest key.
- **Storing the representative or the age bracket "for later".** No approved scope needs them; stored data is
  liability (LGPD art. 6).
- **Letting the registry overwrite `supplier.legal_nature` or `kind`.** Two classifiers writing one column; the
  ADR-021 §6 rule would silently depend on a monthly external file.
- **Using the branch's own dates for a branch supplier.** It would flag long-established companies as new.
