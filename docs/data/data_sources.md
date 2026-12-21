---
id: data-sources
title: "Data Sources — External APIs and Local Files"
type: data
status: current
tags: [data-sources, api, camara, cgu, siop, ceap, csv, rfb, cnpj]
related: [data/data_dictionary, data/etl_pipeline]
created: 2026-04-07
updated: 2026-11-15
summary: "Data sources actually ingested — Câmara CEAP annual ZIPs and Open Data API, the CGU amendments CSV (SIOP author codes) and the Receita Federal CNPJ registry + QSA (monthly open release, streamed from a WebDAV share) — plus sources documented but not ingested (IBGE, TSE). URLs, formats, auth, local paths, and which pipeline reads each."
---

# Data Sources

## Summary — what is ingested today

*(For detailed 2026 data coverage audits, see [`docs/data/data_freshness_2026-10.md`](data_freshness_2026-10.md))*

| Source / loader | Downloads itself? | URL | Size (measured on 2025 scope) | Status / Notes |
| --- | --- | --- | --- | --- |
| Câmara identity (`camara_identity_loader.py`) | Yes (cached in `ingestion/.cache/http`) | `https://dadosabertos.camara.leg.br/api/v2/deputados?idLegislatura=N`, `/deputados/{id}` | ~930 calls for legs 56–57 (~3 min); ~2k calls for legs 52–57 | Active v2 identity source (CPFs redacted before cache write); also the source of each deputy's official photo URL (`urlFoto`, stored, never downloaded; ADR-025) |
| Senado identity (`senado_identity_loader.py`) | Yes (cached in `ingestion/.cache/http`) | `https://legis.senado.leg.br/dadosabertos/senador/lista/legislatura/{n}`, `/senador/{code}`, `/senador/{code}/mandatos` | 318 codes listed for legs 56–57 (~1 min) | Active v2 identity source (also each senator's official photo URL, `UrlFotoParlamentar`, upgraded from `http://` to https and stored, never downloaded; ADR-025); if Senado returns a transient HTTP 503 after retries, re-run to resume from cache |
| Câmara CEAP annual ZIPs (`ceap_v2_loader.py`) | Yes (`ceap_v2_loader` deletes ZIP after success) | `http://www.camara.leg.br/cotas/Ano-{year}.csv.zip` (301 → `https`) | ~5.4 MB ZIP for 2020, ~6.9 MB for 2021 and 2025 (~30–80 MB unzipped per year) | Active for v2 `quota_expense` (2020–2026; the 2020–2021 backfill needed no loader change, see § CEAP Annual Bulk Files) |
| Senado CEAPS (`ceaps_loader.py`) | Yes (redacted copy saved in `ingestion/.cache/ceaps/{year}.json`) | `https://adm.senado.gov.br/adm-dadosabertos/api/v1/senadores/despesas_ceaps/{year}` | ~10 MB JSON for 2025 (23,826 rows); 6.2 MB (14,088 records) for 2020 and 7.6 MB (16,827) for 2021 | Active v2 `quota_expense` source (`house='senado'`, 2020–2026) |
| CGU single amendments ZIP (`cgu_amendments_loader.py`) | Yes (`--keep-zip` to retain in `ingestion/.cache/cgu/EmendasParlamentares.zip`) | `https://dadosabertos-download.cgu.gov.br/PortalDaTransparencia/saida/emendas-parlamentares/EmendasParlamentares.zip` | ~32.5 MB ZIP (all years in one file: `PorFavorecido` CSV ~183 MB, `EmendasParlamentares.csv` ~47 MB, `Convenios` ~26 MB) | Current v2 source (2020–2026, all types per `DATA_PROFILE`; see § 2 below). Reads all three members: `PorFavorecido`, `EmendasParlamentares.csv` and, since migration 015, `Convenios` (→ `amendment_convenio`, ADR-023) |
| CGU amendments CSV / ZIP (`emendas_por_favorecido_partidos.csv` or `EmendasParlamentares.zip`, `amendments_loader.py`) | Yes in CGU-ZIP mode; No for research CSV | Same CGU ZIP URL above, or local CSV | ~32.5 MB ZIP / 6.7 MB CSV | **Removed in P3-7** (fed the legacy tables via the removed `amendments_loader`; the CGU ZIP is loaded only by `cgu_amendments_loader` now) |
| Câmara Open Data API `/deputados/{id}/despesas` (`ceap_api_fetcher.py`) | Yes | `https://dadosabertos.camara.leg.br/api/v2/deputados/{id}/despesas` | — | **Removed in P3-7** (the loader; the endpoint was broken upstream, `x-total-count: 0` since 2026-10-06) |
| Receita Federal CNPJ release (`rfb_cnpj_loader.py`) | Yes, one ZIP at a time (`ingestion/.cache/rfb/<YYYY-MM>/`, kept until the load succeeds so a retry reuses them, then deleted; ADR-029) | `https://arquivos.receitafederal.gov.br/public.php/webdav/Dados/Cadastros/CNPJ/YYYY-MM/` (WebDAV public share; § 2a) | 7.81 GB per monthly release (7.5 GB read; the largest ZIP is 2.28 GB); ≈ 105 k registry rows and an estimated 250–350 k partner rows kept | Active since migration 018 (ADR-028): registry card + QSA of the suppliers with a CNPJ (`supplier_registry`, `supplier_partner`, `registry_lookup`); run by hand with `make rfb`, not part of `make data-v2` |
| IBGE municipalities API | — | `https://servicodados.ibge.gov.br/api/v1/localidades/municipios` | — | Not ingested |
| TSE election results | — | — | — | Not ingested (research only) |

Real-data volumes (see `context/status.md`): 1,522,678 v2 quota rows over 2020–2026 (Câmara 1,394,317 + Senado 128,361, measured 2026-11-11; `data/data_freshness_2026-11.md`) and 654,601+ amendment payments over 2020–2026 (`data/p3_5_rehearsal_2026-11.md`).

---

## 1. Câmara dos Deputados — Open Data API

**Base URL:** `https://dadosabertos.camara.leg.br/api/v2/`  
**Auth:** None (public API)  
**Docs:** `https://dadosabertos.camara.leg.br/swagger/api.html`  
**Format:** JSON

### Key Endpoints (Câmara)

| Endpoint | What it returns |
| --- | --- |
| `GET /deputados` | List of all current deputies with IDs, names, party, state, photo (was read by the removed `ceap_api_fetcher`) |
| `GET /deputados/{id}` | Full deputy profile — used by `camara_identity_loader` for identity details |
| `GET /deputados?idLegislatura=N` | Used by `camara_identity_loader` for mandate details |
| `GET /deputados/{id}/despesas?ano=Y` | CEAP expenses for one deputy, paginated via `links[rel=next]` — was read by the legacy `ceap_api_fetcher`, removed in P3-7. **BROKEN UPSTREAM:** currently returns empty data for all deputies/years. Probe with: `curl -sI "https://dadosabertos.camara.leg.br/api/v2/deputados/204554/despesas?ano=2026&itens=1" | grep x-total-count` |

**Key field:** `id` (integer) — the canonical Câmara ID for each deputy. Maps to `camara_id` in our schema.

### Key Endpoints (Senado)

| Endpoint | What it returns |
| --- | --- |
| `GET /senador/lista/legislatura/{n}` | List of senators for a legislature — used by `senado_identity_loader` |
| `GET /senador/{code}` | Full senator profile — used by `senado_identity_loader` for identity details and the official photo URL |
| `GET /senador/{code}/mandatos` | Senator mandates — used by `senado_identity_loader` for mandate details |


### CEAP Annual Bulk Files

**URL pattern:** `http://www.camara.leg.br/cotas/Ano-{year}.csv.zip`  
**Years available upstream:** 2009 onward (one file per year, refreshed daily)  
**Years loaded:** 2020–2026 via ZIP (the `Makefile` `YEARS` default; journalism layer PR A1 added 2020 and 2021)  
**Format:** CSV inside ZIP  
**Size:** ~30–80MB unzipped per year  
**Auth:** None

**2020 and 2021 files (verified 2026-11-11):** `Ano-2020.csv` has 167,144 rows and `Ano-2021.csv` 218,761, both with the same 32 columns, in the same order, as every later year (the layout the loader reads; `ingestion/tests/test_quota_source_layout.py` freezes it), `codLegislatura = 56`, and the documented quirks (`ideDocumento = 0`, signed refunds, leadership rows without `ideCadastro`: `data_quality.md` A12).

**Key field in CEAP CSV:** `ideCadastro` — this is the `camara_id`. It links expenses to deputies without name matching. Decode with `utf-8-sig` (accents break otherwise). `ceap_v2_loader` matches it to the Câmara mandate by `mandate.house_member_id` and expense date (`pick_mandate`; identity must load first).

### Senators' CEAPS

**URL:** `https://adm.senado.gov.br/adm-dadosabertos/api/v1/senadores/despesas_ceaps/{year}`  
**Years loaded:** 2020–2026 (2020: 14,088 records, 2021: 16,827 — the same 13 keys as later years, frozen in `ingestion/tests/test_quota_source_layout.py`)  
**Status:** Now ingested into v2 tables. It uses a JSON list format; responses are not cached by `CachedHttp`; `main` saves a redacted copy to `<cache>/ceaps/{year}.json` (no `detalhamento`; individuals' CPFs replaced by their SHA-256 hash).

---

## 2. CGU — Portal da Transparência (Amendments)

**Portal:** `https://portaldatransparencia.gov.br/emendas/consulta`  
**Open data page:** `https://dados.gov.br/dataset?tags=Emendas+Parlamentares`  
**Auth:** None (public)  
**Cadence:** Published daily by CGU. `cgu_amendments_loader` downloads `https://dadosabertos-download.cgu.gov.br/PortalDaTransparencia/saida/emendas-parlamentares/EmendasParlamentares.zip` to `ingestion/.cache/cgu/`, reads `EmendasParlamentares_PorFavorecido.csv`, the per-emenda CSV `EmendasParlamentares.csv` and the convênios CSV `EmendasParlamentares_Convenios.csv` (which has no convenente CNPJ; ADR-023), and deletes the ZIP only when it was downloaded (no `--zip`), `--keep-zip` is not set and every step was ok; a `--zip` file is never deleted.

SIOP author codes are resolved to person + house via `siop_authors` (ADR-021).

**Legacy (historical; the loader and its tables were removed in P3-7).** The local-file `amendments_loader` mapping below fed the old `amendments`/`deputies` tables.

**Author ids are SIOP ids, not Câmara ids.** The CSV's `Código do Autor da
Emenda` comes from the federal budget system (SIOP) and lives in a different
id space from the Câmara's `ideCadastro`. `amendments_loader` maps each
author onto the canonical Câmara id by normalised name at load time
(`common.resolve_canonical_id`, ADR-010/011/012); authors with no confident
1:1 match (senators, ex-deputies, homonyms) stay on their SIOP id.

### Legacy local CSV (removed)

Until P3-7 a legacy `amendments_loader.py` read a pre-cleaned amendments CSV prepared outside
this repository. It was removed in P3-7: every loader now downloads its own data from the URLs in
the summary table above, and `cgu_amendments_loader` loads every amendment type from the
downloadable `EmendasParlamentares.zip` (`data/etl_pipeline.md`).

---

## 2a. Receita Federal — CNPJ open data (registry and QSA of the suppliers)

**Loader:** `ingestion/pipelines/rfb_cnpj_loader.py` (`make rfb`), ADR-028. **Auth:** none (the public share's token is the WebDAV user, empty password; settings `RFB_WEBDAV_URL`, `RFB_SHARE_TOKEN`, `RFB_CNPJ_PATH`).  
**Cadence:** monthly (`Dados/Cadastros/CNPJ/YYYY-MM/`, newest `2026-10`, folder modified 2026-10-13); the catalogue page `dados.gov.br/dados/conjuntos-dados/cadastro-nacional-da-pessoa-juridica---cnpj` is marked "Desatualizado" but the share is current.  
**Licence:** open government data (Portaria RFB 1.384/2016, Decreto 8.777/2016).  
**Moved:** the URL the exploration report quoted (`https://arquivos.receitafederal.gov.br/dados/cnpj/dados_abertos_cnpj/`) answers "página não encontrada" and `dadosabertos.rfb.gov.br` does not resolve; the files are only reachable through the Nextcloud public share (root `https://arquivos.receitafederal.gov.br/` → `index.php/s/<token>`). The share's `index.php/s/…/download?path=…` form drops the folder and is not reliable; the loader uses WebDAV: `PROPFIND` (Depth 1) on `…/public.php/webdav/Dados/Cadastros/CNPJ/` lists the month folders, and `GET …/<YYYY-MM>/<file>.zip` under the same basic auth downloads a file.

| Files of one `YYYY-MM` folder | Bytes (2026-10) | Used |
| --- | --- | --- |
| `Empresas0–9.zip` | 1.39 GB (`Empresas0` 571 MB) | Yes: company registry card |
| `Estabelecimentos0–9.zip` | 5.42 GB (`Estabelecimentos0` 2.28 GB) | Yes: opening date, status, CNAE, UF, municipality |
| `Socios0–9.zip` | 0.69 GB | Yes (unless the profile sets `enrichment.partners: false`): the QSA |
| `Cnaes`, `Naturezas`, `Qualificacoes`, `Motivos`, `Municipios` `.zip` | < 50 KB each | Yes: code tables → `registry_lookup` |
| `Simples.zip` (311 MB), `Paises.zip` | — | **No** (never downloaded) |

**Layout** (header-less, `;`-separated, every field quoted, latin-1; verified 2026-11-11 on real lines of the 2026-10 release — the layout PDF the plan cited is not in the share):

| Table | Columns (count) | Used columns (0-based) |
| --- | --- | --- |
| Empresas (7) | cnpj_basico, razao_social, natureza_juridica, qualificacao_responsavel, capital_social (decimal comma), porte, ente_federativo | 0, 1, 2, 4, 5 |
| Estabelecimentos (30) | cnpj_basico, cnpj_ordem, cnpj_dv, identificador_matriz_filial (1 matriz / 2 filial), nome_fantasia, situacao_cadastral, data_situacao_cadastral, motivo, cidade_exterior, pais, data_inicio_atividade, cnae_fiscal_principal, cnae_fiscal_secundaria (comma list), tipo_logradouro … complemento, bairro, cep, uf, municipio, ddd/telefone ×2, ddd/fax, correio_eletronico, situacao_especial, data_situacao_especial | 0–3, 5, 6, 10, 11, 12, 19, 20 |
| Socios (11) | cnpj_basico, identificador_de_socio (1 PJ / 2 PF / 3 estrangeiro), nome_socio, cnpj_cpf_do_socio, qualificacao_do_socio, data_entrada_sociedade, pais, representante_legal, nome_do_representante, qualificacao_do_representante, faixa_etaria | 0–5 |
| Lookups (2) | code, description | both |

- A natural person's `cnpj_cpf_do_socio` is the Receita's mask `***123456**`; a **legal-entity partner's is its 8-digit CNPJ root** (not a full CNPJ); the representative's CPF is masked the same way (and not stored).
- Dates are `yyyymmdd`; `0`, `00000000` and blank mean "no date".
- **MEI names embed the owner's CPF** in `razao_social` (`NAME 12345678901`): 11,079 of 17,916 companies (62 %) in the `Empresas9` partition sampled on 2026-11-11 (see `data/data_quality.md` § B1, B4). Every stored name is masked before it is written.
- Status codes seen: `01` Nula, `02` Ativa, `03` Suspensa, `04` Inapta, `08` Baixada; size codes `00`, `01` Microempresa, `03` Empresa de pequeno porte, `05` Demais (`rfb_cnpj_reader.REGISTRATION_STATUS`, `COMPANY_SIZE`); other codes are stored with a NULL label and counted (`unknown_lookup_codes`).
- Data not parsed at all (minimisation, ADR-028): addresses, phones, e-mail, trade name, representative, age bracket, `Simples`.
- Throughput and size of a full run: see `data/etl_pipeline.md` § "RFB registry and QSA loader".

---

## 3. IBGE — Brazilian Institute of Geography and Statistics

**API:** `https://servicodados.ibge.gov.br/api/v1/localidades/municipios`  
**Auth:** None  
**Format:** JSON  
**What it returns:** All 5,570 Brazilian municipalities with IBGE 7-digit codes, names, and state (UF)

**Not ingested.** It was planned for `:Municipality`/`:State` nodes, which were later removed from the graph (ADR-013). The `municipalities` table (migration 001) has no loader; beneficiary municipality/UF come from the amendments CSV as plain text.

---

## 4. TSE — Electoral Court (not ingested)

**Portal:** `https://www.tse.jus.br/eleicoes/estatisticas/repositorio-de-dados-eleitorais`  
**Note:** Not ingested by Cotagraph.

---

## Load order

See `data/etl_pipeline.md` for the run order (`make data-v2`: identity first, then the
quota and amendment loaders, then `graph-v2`).
