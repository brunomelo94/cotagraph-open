---
id: process-localization
title: "Localization — Language Strategy and i18n Plan"
type: process
status: decided
tags: [localization, i18n, portuguese, english, react-i18next]
created: 2026-04-07
updated: 2026-11-28
summary: "English for all code, docs, and agent communication. Portuguese for frontend user-facing text (hardcoded today; react-i18next is an optional future step, not adopted). Database values preserved in original language."
---

# Localization — Language Strategy

## Decision

| Context | Language | When |
| --- | --- | --- |
| Source code (variable names, functions, types) | English | Always |
| Code comments | English | Always |
| Git commit messages | English | Always |
| All files in `docs/` | English | Always |
| Agent communication | English | Always |
| Frontend UI text (labels, buttons, tooltips, messages) | Portuguese | Always (implemented) |
| Error messages shown to users | Portuguese | Always (implemented) |
| Database column values from government sources | Portuguese (preserved as-is) | Always |
| Deputy/beneficiary names in the graph | Portuguese (preserved as-is) | Always |

**Rationale:** The primary end-users (Brazilian citizens, journalists, researchers) speak Portuguese. Developers and AI agents working on the codebase communicate in English — the lingua franca of software development and the language with the best AI model coverage.

---

## Current Implementation

All user-facing strings are written in Portuguese directly in the
components (e.g. the search placeholder `Buscar parlamentar, empresa ou CNPJ`,
`Mostrando N de M vizinhos`, error states such as the search box's outage
message). There is no i18n library and no translation files: `react-i18next`
is not a dependency (`frontend/package.json`). Money is formatted as BRL with
`pt-BR` conventions (`frontend/src/utils/format.ts`).

Domain terms have one home, `frontend/src/lib/labels.ts`: a person is **Deputado(a) federal** or
**Senador(a)** by the mandate they hold ("Parlamentar" covers both, and is what the UI says when the
role is unknown), never one for the other; amendment authors that are not people read **Bancada
estadual**, **Comissão**, **Relator-geral** or, for an unresolved SIOP author code, **Autor pendente
de identificação**; money from the quota is **Cota parlamentar** (under v2: net, "líquido", refunds already
subtracted); amendment types are **Individual · Finalidade definida**, **Individual · Transferência
especial**, **Bancada**, **Comissão**, **Relator**. See `architecture/domain_model.md` for the
English terms they map to. Amendment page and official-portal links (journalism plan A4, ADR-023): **Convênios vinculados**, **Convenente**, **Objeto**, **Publicação**, **Valor do convênio (valor pactuado, não é pagamento)** (a convênio's value is never called a payment), **Ver no Portal da Transparência**, **Ver no TransfereGov**, **Ver emenda no Portal da Transparência**; every external link also reads "(abre em nova aba)" for screen readers (`EXTERNAL_LINK_LABELS` in `labels.ts`). Indicators page (journalism plan A7, ADR-024): **Indicadores de Concentração e Recorrência**, **Auditoria cívica**, the mandatory **Aviso legal e metodológico** (`DISCLAIMER_PT`), **Baixar planilha (Excel)**, **Baixar evidências (Excel)**, **Baixar CSV (usuários avançados de planilhas)**, **Baixar evidências (CSV)**, **Valor mínimo (R$)**, and the legal-nature filter groups **Empresas (fins lucrativos)**, **Entidades sem fins lucrativos**, **Entes públicos**, **Outras naturezas ou não informada** (`legalNatureGroupLabel` in `labels.ts`). Indicator downloads rework (ADR-026, ADR-027): the Excel file is the primary download and the CSV the option for spreadsheet power users, with a help note on accents (`DOWNLOAD_HELP` in `lib/indicators.ts`); **Baixar LEIA-ME (.txt)**, **Ver o LEIA-ME deste arquivo**, the download button states (**Gerando arquivo…**, **Arquivo baixado: N linhas.** / **Arquivo baixado.**, and failure notices in `frontend/src/lib/download.ts`), plus the backend enums translated into pt-BR (`backend/app/indicator_labels.py`). Indicator `dirigente_comum` (ADR-031): title **Sócio ou dirigente comum a entidades pagas pelo mesmo parlamentar**, the reading **vínculo cadastral em base pública, não identidade confirmada**, columns **Pessoas do QSA em comum**, **Menor parcela do parlamentar**, **Caminho do pagamento** with the payment paths **Convênio**, **Pagamento direto**, **Convênio e pagamento direto** (`PAYMENT_PATH_LABELS` in `labels.ts`, the same strings as `indicator_labels.py`). **Wording policy:** an indicator is a *padrão estatístico*, never an accusation — no title, label or sentence outside the disclaimer's own clause uses `fraude`, `corrupção`, `desvio`, `suspeit-`, `esquema`, `laranja`, `nepotismo`, `captur-` or `irregular-` (the "never / always" table of `data/indicators_methodology.md`; enforced by `frontend/tests/unit/indicators.spec.ts` and the `indicadores` gate). Photos (ADR-025): the portrait of a person is announced as **Foto oficial de {nome}**, and the initials fallback as **Sem foto oficial de {nome}**; next to a visible name the image is decorative (no text).

Receita Federal registry and QSA on the company page (journalism plan B2, ADR-028): sections **Cadastro na Receita Federal** and **Quadro societário (QSA)**; fields **Início de atividade**, **Capital social**, **Porte**, **Situação cadastral**, **Natureza jurídica**, **Atividade principal (CNAE)**, **Razão social**, **Município-UF**, **Estabelecimento** (**Matriz** / **Filial**); partner kinds **Pessoa física**, **Pessoa jurídica**, **Sócio estrangeiro**; table columns **Nome**, **Tipo**, **Qualificação**, **Entrada na sociedade**, **Documento (como publicado)**. A natural person's document is shown as the Receita masks it (`***.123.456-**`) under the note "CPF parcialmente ocultado pela Receita Federal; dados do cadastro público, na forma publicada pelo próprio cadastro. Snapshot AAAA/MM." The copy lives in `lib/labels.ts` (`REGISTRY_COPY`, `PARTNER_DOCUMENT_NOTE`, `PARTNER_EMPTY_STATE`) and `tests/unit/registry.spec.ts` fails the build on an accusatory term or an ownership word ("dono", "proprietário"): a partner is not necessarily an owner.

Editorial dataviz phase 1 (money trail flow & indicator scatter): **Trilha do dinheiro: Autor → Beneficiários → Convênios**, **Intermediário financeiro de pagamento (não é o executor final)**, **Valor pactuado no convênio (não entra no total de pagamentos)**, **Visão gráfica do indicador**, and the static visual legend of legal-nature shapes.

Editorial dataviz phase 2 (macro timeline & peer comparison): **Emendas por tipo e Cota parlamentar** (guided steps **1 · Visão geral**, **2 · Emendas Pix**, **3 · Relator e Bancadas**, **4 · Emendas vs. Cota**; unit toggle **Valores (R$)** / **Participação (%)**; caveat **Valores pagos líquidos (estornos descontados), agrupados por ano do pagamento — uma emenda de 2022 paga em 2024 entra em 2024.**) and **Comparação com pares** (same-house distribution with **Faixa central P25–P75**, **Mediana**, percentile rank, metric toggles **Emendas** / **Cota parlamentar** / **Total unificado**, and period toggles **Em exercício** / **Todos na Casa**, strictly neutral wording with no wrongdoing implications).

Rule for agents: any new user-facing text (labels, headings, empty and error
states) is Portuguese; identifiers, comments and logs stay English.

---

## Optional Future: react-i18next

Only worth doing if a second UI language is ever needed. The original plan,
kept for reference:

```
frontend/src/
└── locales/
    ├── pt-BR/
    │   ├── common.json     # shared strings (buttons, labels)
    │   ├── graph.json      # graph page strings
    │   ├── deputy.json     # deputy page strings
    │   └── errors.json     # error messages
    └── en/
        └── common.json
```

```typescript
const { t } = useTranslation('graph')
<button>{t('explore_graph')}</button>
// pt-BR/graph.json: { "explore_graph": "Explorar grafo" }
```

`pt-BR` would remain the default, with no locale switcher.

---

## Government Data in Portuguese

Deputy names, beneficiary names, policy areas, amendment types, and municipality names are stored and displayed in Portuguese exactly as they appear in the source data. These are proper nouns and official classifications — they are not translated.

Examples:

- Deputy: `ARTHUR LIRA` (preserved as-is)
- Beneficiary: `PREFEITURA MUNICIPAL DE MACEIÓ` (preserved)
- Policy area: `Saúde` (preserved)
- Amendment type: `Emenda Individual - Transferências Especiais` (preserved)

---

## Future Consideration

If Cotagraph is ever opened to international audiences (researchers outside Brazil), adopt the react-i18next structure above first, then add English strings. Until then, extracting strings would be cost without benefit.
