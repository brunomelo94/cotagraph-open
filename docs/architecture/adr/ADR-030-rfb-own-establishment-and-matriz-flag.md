---
id: adr-030-rfb-own-establishment-and-matriz-flag
title: "ADR-030: RFB Registry — Own-Establishment Attributes and Head-Office Identification via identificador_matriz_filial (Partially Supersedes ADR-028)"
type: adr
status: decided
tags: [data-v2, suppliers, rfb, cnpj, ingestion, data-quality]
related: [adr-028-rfb-registry-enrichment-and-qsa-privacy, data/etl_pipeline, data/data_dictionary, architecture/database_schema]
created: 2026-11-20
summary: "Partially supersedes ADR-028 §3. The RFB CNPJ loader identifies a company's head office via Estabelecimentos's identificador_matriz_filial ('1' = head office, '2' = branch) instead of assuming cnpj_ordem == '0001', derives is_headquarters from that field, and reads establishment-level attributes (registration status, status date, UF, municipality, and main/secondary CNAE) from the supplier's own establishment rather than copying the head office's onto branches. Only opening_date continues to come from the head office so a newly opened branch of an established company does not appear newly founded."
---

# ADR-030: RFB Registry — Own-Establishment Attributes and Head-Office Identification via `identificador_matriz_filial` (Partially Supersedes ADR-028)

## Status

Decided — 2026-11-20. Partially supersedes ADR-028 §3 (the establishment-selection and `is_headquarters` rules; ADR-028 itself stays unedited except for the supersession pointer in its Status section).

## Context

ADR-028 §3 had two rules for `supplier_registry`:

1. It treated `cnpj_ordem == "0001"` (`HEADQUARTERS_ORDER`) as the head office (`matriz`), ignoring the RFB `Estabelecimentos` column `identificador_matriz_filial` (`"1"` = head office, `"2"` = branch).
2. For a branch supplier (`is_headquarters = false`), it copied **all** establishment-level fields — `registration_status_code`, `registration_status`, `registration_status_date`, `cnae_main_code`, `cnae_main`, `cnae_secondary_codes`, `uf`, `municipality_code`, `municipality`, and `opening_date` — from the `0001` establishment onto the branch's `supplier_registry` row.

The original goal of using the head office in ADR-028 §3 was specifically so that a newly opened branch of an established company would not look like a newly opened company (`opening_date`). Copying the remaining establishment-level fields caused two defects:

- An active branch whose `0001` establishment is closed, suspended, or unfit (`Baixada`, `Suspensa`, `Inapta`) appeared non-active in `supplier_registry`, and vice versa.
- Companies whose head office is not order `0001` (e.g., after a head-office transfer between establishments) were misclassified as branches or matched to the wrong establishment for `opening_date`.

## Decision

1. **Identify the head office by `identificador_matriz_filial`.** Both `rfb_cnpj_reader.iter_establishments` and `rfb_cnpj_loader` identify the head office of a `cnpj_basico` root using `identificador_matriz_filial == "1"` (`EstablishmentRow.is_headquarters is True`), not `cnpj[8:12] == "0001"`.
2. **Derive `is_headquarters` from the supplier's own establishment.** `supplier_registry.is_headquarters` is `own.is_headquarters` (`True` when `identificador_matriz_filial == "1"`, `False` when `"2"`, `None` when the supplier's own establishment is absent from `Estabelecimentos`).
3. **Separate company opening date from own-establishment attributes.**
   - `registration_status_code`, `registration_status`, `registration_status_date`, `cnae_main_code`, `cnae_main`, `cnae_secondary_codes`, `uf`, `municipality_code`, and `municipality` come from the supplier's **own** establishment (`own`).
   - `opening_date` continues to come from the company's **head office** (`hq.opening_date`, falling back to `own.opening_date` if the head office is absent), preserving ADR-028's goal that a new branch of an old company does not appear newly founded and keeping `supplier_registry` and `indicator_inicio_recente` (migration 019) unchanged without a schema migration.

## Consequences

- No schema migration is required; existing `supplier_registry` columns and API contracts (`RegistryCard`) keep their names and types.
- `supplier_registry` rows loaded before this change retain their previous values until the next `make rfb` reload.
- `frontend/src/lib/labels.ts` (`REGISTRY_COPY.branchNote`) and `backend/app/queries/suppliers.py` (`RegistryCard` docstring) are updated so the UI and API documentation accurately state that only `opening_date` comes from the head office for a branch.
