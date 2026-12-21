"""concentration and recurrence indicators (ADR-024): the `legal_nature_group` function, the plain helper view
`indicator_amendment_flow` and seven materialised views `indicator_<code>`, each with a unique `row_key`
for REFRESH ... CONCURRENTLY. Derived read model only: no fact table changes. The views are refreshed by
`pipelines/v2_read_model.py` after `person_totals` (they read `supplier_totals` and
`person_current_mandate`); the thresholds below are the constants the UI shows and
`docs/data/indicators_methodology.md` documents.

Rules shared by every view (ADR-024 section 2):
- a ranked supplier is graph-eligible (`supplier_graph_eligible`): never an individual aggregate, an
  unidentified beneficiary or the payment intermediary (Banco do Brasil);
- a payer is a person (across houses, one person counts once) or a collective author (bancada, comissao,
  relator); person_unresolved and unknown authors are never a payer and are never named;
- shares use the whole amendment money of the supplier / person in the year as the denominator (excluded
  beneficiaries and authors included), the exclusions only decide who may be named and ranked;
- money is signed (estornos netted), years are payment years, and `rank` orders by the view's money
  measure within the year (or overall for the views without a year).

Revision ID: 016
Revises: 015
Create Date: 2026-11-10
"""
from typing import Sequence, Union

from alembic import op

revision: str = "016"
down_revision: Union[str, None] = "015"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CODES = (
    "sobreposicao", "autor_unico", "concentracao_autor", "concentracao_coletiva", "cota_compartilhada",
    "fora_da_uf", "recorrencia",
)

# CONCLA groups of the legal natures the CGU publishes (accent-free upper-case prefixes). `public` is the
# same set as ingestion `supplier_dim.PUBLIC_NATURE_PREFIXES` (ADR-021 section 6; a parity test in
# ingestion/tests/test_v2_read_model.py keeps them equal). State-owned companies, cooperatives, notaries,
# condominiums, international bodies and anything unlisted are `unknown`. When the nature is absent the
# supplier kind decides `public` (quota-only public entities carry no nature). `public.immutable_unaccent`
# is schema-qualified on purpose: materialised-view population and refresh run with a restricted
# search_path (PostgreSQL 17), where an unqualified function inside a function body is not found
# (the same reason migration 006 qualifies `public.unaccent`).
LEGAL_NATURE_GROUP = """
CREATE FUNCTION legal_nature_group(p_legal_nature text, p_kind text DEFAULT NULL) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE
AS $$
    SELECT CASE
        WHEN f.n LIKE ANY (ARRAY[
            'ORGAO PUBLICO%', 'AUTARQUIA%', 'FUNDACAO PUBLICA%', 'FUNDO PUBLICO%', 'CONSORCIO PUBLICO%',
            'MUNICIPIO%', 'ESTADO OU DISTRITO FEDERAL%', 'UNIAO%'
        ]) THEN 'public'
        WHEN f.n LIKE ANY (ARRAY[
            'ASSOCIACAO PRIVADA%', 'FUNDACAO PRIVADA%', 'ORGANIZACAO RELIGIOSA%', 'SERVICO SOCIAL AUTONOMO%',
            'ENTIDADE SINDICAL%', 'PARTIDO POLITICO%', 'FUNDO PRIVADO%', 'COMUNIDADE INDIGENA%',
            'FUNDACAO OU ASSOCIACAO DOMICILIADA NO EXTERIOR%',
            'ESTABELECIMENTO NO BRASIL DE FUNDACAO OU ASSOCIACAO ESTRANGEIRAS%'
        ]) THEN 'nonprofit'
        WHEN f.n LIKE ANY (ARRAY[
            'SOCIEDADE EMPRESARIA%', 'SOCIEDADE ANONIMA%', 'EMPRESARIO (INDIVIDUAL)%',
            'EMPRESA INDIVIDUAL DE RESPONSABILIDADE LIMITADA%', 'SOCIEDADE SIMPLES%', 'CONSORCIO DE SOCIEDADES%',
            'GRUPO DE SOCIEDADES%', 'SOCIEDADE EM CONTA DE PARTICIPACAO%', 'SOCIEDADE UNIPESSOAL DE ADVOCACIA%',
            'EMPRESA DOMICILIADA NO EXTERIOR%', 'ESTABELECIMENTO NO BRASIL DE SOCIEDADE ESTRANGEIRA%'
        ]) THEN 'for_profit'
        WHEN f.n = '' AND p_kind = 'public_entity' THEN 'public'
        ELSE 'unknown'
    END
    FROM (SELECT upper(btrim(coalesce(public.immutable_unaccent(p_legal_nature), ''))) AS n) f
$$
"""

# The UF of the author's mandate of every person-authored amendment (ADR-021 section 2), read through the
# `amendment_mandate` view so the mandate rule keeps its single home (migration 012). A wrapper function
# because materialised-view population and refresh run with a restricted search_path (PostgreSQL 17),
# where the body of `mandate_for_amendment` (unqualified `mandate`) cannot resolve its tables; the
# function's own SET search_path makes the nested call resolve. Not inlinable by design.
AMENDMENT_AUTHOR_UF = """
CREATE FUNCTION indicator_amendment_author_uf()
RETURNS TABLE (amendment_id integer, person_id integer, uf character(2))
LANGUAGE sql STABLE PARALLEL SAFE
SET search_path = public, pg_catalog
AS $$
    SELECT am.amendment_id, am.person_id, m.uf
    FROM amendment_mandate am
    JOIN mandate m ON m.id = am.mandate_id
$$
"""

# One row per amendment payment with the payer identity every indicator uses. payer_key is NULL for
# person_unresolved and unknown authors (never a payer, never named).
AMENDMENT_FLOW = """
CREATE VIEW indicator_amendment_flow AS
SELECT ap.beneficiary_supplier_id AS supplier_id,
       extract(year FROM ap.payment_month)::integer AS year,
       ap.value_brl,
       a.id AS amendment_id,
       au.id AS author_id,
       au.kind AS author_kind,
       au.person_id,
       CASE WHEN au.person_id IS NOT NULL THEN 'person'
            WHEN au.kind IN ('bancada', 'comissao', 'relator') THEN 'collective' END AS payer_kind,
       CASE WHEN au.person_id IS NOT NULL THEN 'person_' || au.person_id
            WHEN au.kind IN ('bancada', 'comissao', 'relator') THEN 'author_' || au.id END AS payer_key
FROM amendment_payment ap
JOIN amendment a ON a.id = ap.amendment_id
JOIN author au ON au.id = a.author_id
"""

# S1: a company paid by both the amendments and the quota (at most five quota payers), 2020-2026 together.
SOBREPOSICAO = """
CREATE MATERIALIZED VIEW indicator_sobreposicao AS
SELECT 'supplier_' || st.supplier_id AS row_key,
       (row_number() OVER (ORDER BY st.total_brl DESC, st.supplier_id))::integer AS rank,
       st.supplier_id,
       legal_nature_group(s.legal_nature, s.kind) AS legal_nature_group,
       s.uf AS supplier_uf,
       st.amendment_brl,
       st.quota_brl,
       st.total_brl,
       st.payer_count,
       st.amendment_payer_count,
       st.quota_payer_count,
       (SELECT array_agg(DISTINCT y ORDER BY y) FROM unnest(st.amendment_years || st.quota_years) y) AS years
FROM supplier_totals st
JOIN supplier s ON s.id = st.supplier_id
WHERE st.kind = 'company' AND st.graph_eligible
  AND st.amendment_brl >= 5000 AND st.quota_brl >= 5000 AND st.quota_payer_count <= 5
"""

# S2: a for-profit supplier whose year of amendment money is at least R$ 500,000 and at least 80 % from
# one person.
AUTOR_UNICO = """
CREATE MATERIALIZED VIEW indicator_autor_unico AS
WITH supplier_year AS (
    SELECT f.supplier_id, f.year, sum(f.value_brl) AS total_brl, count(DISTINCT f.payer_key) AS payer_count
    FROM indicator_amendment_flow f
    GROUP BY f.supplier_id, f.year
    HAVING sum(f.value_brl) >= 500000
), person_year AS (
    SELECT f.supplier_id, f.year, f.person_id, sum(f.value_brl) AS person_brl
    FROM indicator_amendment_flow f
    JOIN supplier_year sy ON sy.supplier_id = f.supplier_id AND sy.year = f.year
    WHERE f.payer_kind = 'person'
    GROUP BY f.supplier_id, f.year, f.person_id
), top_person AS (
    SELECT DISTINCT ON (py.supplier_id, py.year) py.supplier_id, py.year, py.person_id, py.person_brl
    FROM person_year py
    ORDER BY py.supplier_id, py.year, py.person_brl DESC, py.person_id
), hit AS (
    SELECT sy.supplier_id, sy.year, tp.person_id, sy.total_brl, tp.person_brl AS top_brl, sy.payer_count
    FROM supplier_year sy
    JOIN top_person tp ON tp.supplier_id = sy.supplier_id AND tp.year = sy.year
    WHERE tp.person_brl >= 0.8 * sy.total_brl
)
SELECT 'supplier_' || h.supplier_id || '.' || h.year AS row_key,
       (row_number() OVER (PARTITION BY h.year ORDER BY h.top_brl DESC, h.supplier_id))::integer AS rank,
       h.supplier_id,
       h.year,
       h.person_id,
       legal_nature_group(s.legal_nature, s.kind) AS legal_nature_group,
       s.uf AS supplier_uf,
       pcm.uf AS author_uf,
       pcm.party,
       pcm.house,
       h.total_brl::numeric(18, 2) AS total_brl,
       h.top_brl::numeric(18, 2) AS top_brl,
       round(h.top_brl * 100 / h.total_brl, 1)::numeric(5, 1) AS share_pct,
       h.payer_count
FROM hit h
JOIN supplier s ON s.id = h.supplier_id AND supplier_graph_eligible(s.kind, s.cnpj)
LEFT JOIN person_current_mandate pcm ON pcm.person_id = h.person_id
WHERE legal_nature_group(s.legal_nature, s.kind) = 'for_profit'
"""

# S3a: a person whose year of amendment money is at least R$ 5,000,000 and at least 50 % went to one
# (ranked) beneficiary.
CONCENTRACAO_AUTOR = """
CREATE MATERIALIZED VIEW indicator_concentracao_autor AS
WITH person_supplier AS (
    SELECT f.person_id, f.year, f.supplier_id, sum(f.value_brl) AS brl
    FROM indicator_amendment_flow f
    WHERE f.person_id IS NOT NULL
    GROUP BY f.person_id, f.year, f.supplier_id
), person_year AS (
    SELECT ps.person_id, ps.year, sum(ps.brl) AS total_brl, count(*) AS beneficiary_count
    FROM person_supplier ps
    GROUP BY ps.person_id, ps.year
    HAVING sum(ps.brl) >= 5000000
), top_beneficiary AS (
    SELECT DISTINCT ON (ps.person_id, ps.year) ps.person_id, ps.year, ps.supplier_id, ps.brl AS top_brl
    FROM person_supplier ps
    JOIN person_year py ON py.person_id = ps.person_id AND py.year = ps.year
    JOIN supplier s ON s.id = ps.supplier_id AND supplier_graph_eligible(s.kind, s.cnpj)
    ORDER BY ps.person_id, ps.year, ps.brl DESC, ps.supplier_id
), hit AS (
    SELECT py.person_id, py.year, tb.supplier_id, py.total_brl, tb.top_brl, py.beneficiary_count
    FROM person_year py
    JOIN top_beneficiary tb ON tb.person_id = py.person_id AND tb.year = py.year
    WHERE tb.top_brl >= 0.5 * py.total_brl
)
SELECT 'person_' || h.person_id || '.' || h.year AS row_key,
       (row_number() OVER (PARTITION BY h.year ORDER BY h.top_brl DESC, h.person_id))::integer AS rank,
       h.person_id,
       h.year,
       h.supplier_id,
       legal_nature_group(s.legal_nature, s.kind) AS legal_nature_group,
       s.uf AS supplier_uf,
       pcm.uf AS author_uf,
       pcm.party,
       pcm.house,
       h.total_brl::numeric(18, 2) AS total_brl,
       h.top_brl::numeric(18, 2) AS top_brl,
       round(h.top_brl * 100 / h.total_brl, 1)::numeric(5, 1) AS share_pct,
       h.beneficiary_count
FROM hit h
JOIN supplier s ON s.id = h.supplier_id
LEFT JOIN person_current_mandate pcm ON pcm.person_id = h.person_id
"""

# S3b: a public entity whose year of amendment money is at least R$ 5,000,000 and at least 80 % from one
# collective author.
CONCENTRACAO_COLETIVA = """
CREATE MATERIALIZED VIEW indicator_concentracao_coletiva AS
WITH supplier_year AS (
    SELECT f.supplier_id, f.year, sum(f.value_brl) AS total_brl, count(DISTINCT f.payer_key) AS payer_count
    FROM indicator_amendment_flow f
    JOIN supplier s ON s.id = f.supplier_id AND s.kind = 'public_entity' AND supplier_graph_eligible(s.kind, s.cnpj)
    GROUP BY f.supplier_id, f.year
    HAVING sum(f.value_brl) >= 5000000
), author_year AS (
    SELECT f.supplier_id, f.year, f.author_id, f.author_kind, sum(f.value_brl) AS author_brl
    FROM indicator_amendment_flow f
    JOIN supplier_year sy ON sy.supplier_id = f.supplier_id AND sy.year = f.year
    WHERE f.payer_kind = 'collective'
    GROUP BY f.supplier_id, f.year, f.author_id, f.author_kind
), top_author AS (
    SELECT DISTINCT ON (ay.supplier_id, ay.year) ay.supplier_id, ay.year, ay.author_id, ay.author_kind, ay.author_brl
    FROM author_year ay
    ORDER BY ay.supplier_id, ay.year, ay.author_brl DESC, ay.author_id
), hit AS (
    SELECT sy.supplier_id, sy.year, ta.author_id, ta.author_kind, sy.total_brl, ta.author_brl AS top_brl,
           sy.payer_count
    FROM supplier_year sy
    JOIN top_author ta ON ta.supplier_id = sy.supplier_id AND ta.year = sy.year
    WHERE ta.author_brl >= 0.8 * sy.total_brl
)
SELECT 'supplier_' || h.supplier_id || '.' || h.year AS row_key,
       (row_number() OVER (PARTITION BY h.year ORDER BY h.top_brl DESC, h.supplier_id))::integer AS rank,
       h.supplier_id,
       h.year,
       h.author_id,
       h.author_kind,
       legal_nature_group(s.legal_nature, s.kind) AS legal_nature_group,
       s.uf AS supplier_uf,
       au.uf AS author_uf,
       h.total_brl::numeric(18, 2) AS total_brl,
       h.top_brl::numeric(18, 2) AS top_brl,
       round(h.top_brl * 100 / h.total_brl, 1)::numeric(5, 1) AS share_pct,
       h.payer_count
FROM hit h
JOIN supplier s ON s.id = h.supplier_id
JOIN author au ON au.id = h.author_id
"""

# S4: a company whose quota money of a year (at least R$ 100,000) comes from two or three parliamentarians
# (net positive in the year) of one UF in both houses. Quota rows without a mandate (leadership) are not
# parliamentarians and are left out.
COTA_COMPARTILHADA = """
CREATE MATERIALIZED VIEW indicator_cota_compartilhada AS
WITH person_year AS (
    SELECT q.supplier_id, q.year, m.person_id, m.house, m.uf, sum(q.net_brl) AS brl
    FROM quota_expense q
    JOIN mandate m ON m.id = q.mandate_id
    JOIN supplier s ON s.id = q.supplier_id AND s.kind = 'company' AND supplier_graph_eligible(s.kind, s.cnpj)
    GROUP BY q.supplier_id, q.year, m.person_id, m.house, m.uf
    HAVING sum(q.net_brl) > 0
), cluster AS (
    SELECT py.supplier_id, py.year,
           count(DISTINCT py.person_id) AS payer_count,
           min(py.uf) AS shared_uf,
           sum(py.brl) AS total_brl,
           array_agg(DISTINCT py.house ORDER BY py.house) AS houses,
           array_agg(DISTINCT py.person_id ORDER BY py.person_id) AS person_ids
    FROM person_year py
    GROUP BY py.supplier_id, py.year
    HAVING count(DISTINCT py.person_id) BETWEEN 2 AND 3
       AND bool_and(py.uf IS NOT NULL) AND count(DISTINCT py.uf) = 1
       AND count(DISTINCT py.house) = 2
       AND sum(py.brl) >= 100000
)
SELECT 'supplier_' || c.supplier_id || '.' || c.year AS row_key,
       (row_number() OVER (PARTITION BY c.year ORDER BY c.total_brl DESC, c.supplier_id))::integer AS rank,
       c.supplier_id,
       c.year,
       legal_nature_group(s.legal_nature, s.kind) AS legal_nature_group,
       s.uf AS supplier_uf,
       c.shared_uf AS author_uf,
       c.houses,
       c.person_ids,
       c.payer_count,
       c.total_brl::numeric(18, 2) AS total_brl
FROM cluster c
JOIN supplier s ON s.id = c.supplier_id
"""

# S6: for-profit beneficiary whose UF differs from the UF of the author's mandate of the amendment
# (ADR-021 section 2, view amendment_mandate): at least R$ 100,000 in the year from one person.
FORA_DA_UF = """
CREATE MATERIALIZED VIEW indicator_fora_da_uf AS
WITH pair_year AS (
    SELECT am.person_id, ap.beneficiary_supplier_id AS supplier_id,
           extract(year FROM ap.payment_month)::integer AS year,
           min(am.uf) AS author_uf,
           sum(ap.value_brl) AS total_brl
    FROM amendment_payment ap
    JOIN indicator_amendment_author_uf() am ON am.amendment_id = ap.amendment_id
    JOIN supplier s ON s.id = ap.beneficiary_supplier_id AND supplier_graph_eligible(s.kind, s.cnpj)
    WHERE legal_nature_group(s.legal_nature, s.kind) = 'for_profit'
      AND s.uf IS NOT NULL AND am.uf IS NOT NULL AND am.uf <> s.uf
    GROUP BY am.person_id, ap.beneficiary_supplier_id, extract(year FROM ap.payment_month)
    HAVING sum(ap.value_brl) >= 100000
)
SELECT 'person_' || p.person_id || '.supplier_' || p.supplier_id || '.' || p.year AS row_key,
       (row_number() OVER (PARTITION BY p.year ORDER BY p.total_brl DESC, p.person_id, p.supplier_id))::integer AS rank,
       p.person_id,
       p.supplier_id,
       p.year,
       legal_nature_group(s.legal_nature, s.kind) AS legal_nature_group,
       s.uf AS supplier_uf,
       p.author_uf,
       pcm.party,
       pcm.house,
       p.total_brl::numeric(18, 2) AS total_brl
FROM pair_year p
JOIN supplier s ON s.id = p.supplier_id
LEFT JOIN person_current_mandate pcm ON pcm.person_id = p.person_id
"""

# S7: the same payer (a person across houses, or a collective author) pays the same ranked beneficiary in
# at least three distinct payment years (net positive) and at least R$ 500,000 in all.
RECORRENCIA = """
CREATE MATERIALIZED VIEW indicator_recorrencia AS
WITH pair_year AS (
    SELECT f.payer_key, f.supplier_id, f.year,
           max(f.person_id) AS person_id,
           max(f.author_id) FILTER (WHERE f.payer_kind = 'collective') AS author_id,
           max(f.author_kind) FILTER (WHERE f.payer_kind = 'collective') AS author_kind,
           sum(f.value_brl) AS brl
    FROM indicator_amendment_flow f
    JOIN supplier s ON s.id = f.supplier_id AND supplier_graph_eligible(s.kind, s.cnpj)
    WHERE f.payer_key IS NOT NULL
    GROUP BY f.payer_key, f.supplier_id, f.year
), pair AS (
    SELECT py.payer_key, py.supplier_id, max(py.person_id) AS person_id, max(py.author_id) AS author_id,
           max(py.author_kind) AS author_kind,
           count(*) FILTER (WHERE py.brl > 0) AS year_count,
           array_agg(py.year ORDER BY py.year) FILTER (WHERE py.brl > 0) AS years,
           sum(py.brl) AS total_brl
    FROM pair_year py
    GROUP BY py.payer_key, py.supplier_id
    HAVING count(*) FILTER (WHERE py.brl > 0) >= 3 AND sum(py.brl) >= 500000
)
SELECT p.payer_key || '.supplier_' || p.supplier_id AS row_key,
       (row_number() OVER (ORDER BY p.total_brl DESC, p.payer_key, p.supplier_id))::integer AS rank,
       p.person_id,
       p.author_id,
       coalesce(p.author_kind, 'person') AS author_kind,
       p.supplier_id,
       legal_nature_group(s.legal_nature, s.kind) AS legal_nature_group,
       s.uf AS supplier_uf,
       coalesce(pcm.uf, au.uf) AS author_uf,
       pcm.party,
       pcm.house,
       p.years,
       p.year_count::integer AS year_count,
       p.total_brl::numeric(18, 2) AS total_brl
FROM pair p
JOIN supplier s ON s.id = p.supplier_id
LEFT JOIN person_current_mandate pcm ON pcm.person_id = p.person_id
LEFT JOIN author au ON au.id = p.author_id
"""

VIEWS = (
    SOBREPOSICAO, AUTOR_UNICO, CONCENTRACAO_AUTOR, CONCENTRACAO_COLETIVA, COTA_COMPARTILHADA, FORA_DA_UF,
    RECORRENCIA,
)


def upgrade() -> None:
    op.execute(LEGAL_NATURE_GROUP)
    op.execute(AMENDMENT_AUTHOR_UF)
    op.execute(AMENDMENT_FLOW)
    for ddl in VIEWS:
        op.execute(ddl)
    for code in CODES:
        op.execute(f"CREATE UNIQUE INDEX uq_indicator_{code}_row_key ON indicator_{code} (row_key)")


def downgrade() -> None:
    for code in reversed(CODES):
        op.execute(f"DROP MATERIALIZED VIEW indicator_{code}")
    op.execute("DROP VIEW indicator_amendment_flow")
    op.execute("DROP FUNCTION indicator_amendment_author_uf()")
    op.execute("DROP FUNCTION legal_nature_group(text, text)")
