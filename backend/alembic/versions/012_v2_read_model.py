"""data foundation v2 read model (P3-1, ADR-022): mandate of an amendment (ADR-021 §2) as one SQL
function + view, supplier_totals and person_current_mandate materialised views, the supplier
display-name gate, the graph eligibility rule (CC-2) and the amendment_payment indicated-by index.
No API reads these yet (the public switch is P3-3/P3-6).

Revision ID: 012
Revises: 011
Create Date: 2026-11-07
"""
from typing import Sequence, Union

from alembic import op

revision: str = "012"
down_revision: Union[str, None] = "011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


AMENDMENT_PROPOSAL_DATE = """
CREATE FUNCTION amendment_proposal_date(amendment_year integer) RETURNS date
LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
AS $$ SELECT make_date(amendment_year - 1, 11, 1) $$
"""

# ADR-021 §2: the author person's mandate in the author's house in force on the proposal date,
# else the nearest one (covered = false). Several in force -> the latest start (a NULL start counts
# as the earliest); ties -> the lowest mandate id. Not STRICT so the planner can inline it.
MANDATE_FOR_AMENDMENT = """
CREATE FUNCTION mandate_for_amendment(p_person_id integer, p_house text, p_year integer)
RETURNS TABLE (mandate_id integer, covered boolean)
LANGUAGE sql STABLE PARALLEL SAFE
AS $$
    SELECT w.id, w.covered
    FROM (
        SELECT m.id, m.start_date,
               (m.start_date IS NULL OR m.start_date <= r.ref) AND (m.end_date IS NULL OR r.ref <= m.end_date)
                   AS covered,
               CASE WHEN m.start_date > r.ref THEN m.start_date - r.ref
                    WHEN m.end_date < r.ref THEN r.ref - m.end_date
                    ELSE 0 END AS distance
        FROM mandate m
        CROSS JOIN (SELECT amendment_proposal_date(p_year) AS ref) r
        WHERE m.person_id = p_person_id AND m.house = p_house
    ) w
    ORDER BY w.covered DESC, CASE WHEN w.covered THEN w.start_date END DESC NULLS LAST, w.distance, w.id
    LIMIT 1
$$
"""

# One row per amendment; mandate_id is NULL for collective and unresolved authors.
AMENDMENT_MANDATE_VIEW = """
CREATE VIEW amendment_mandate AS
SELECT a.id AS amendment_id, a.author_id, au.kind AS author_kind, au.person_id, au.house, a.year,
       mm.mandate_id, mm.covered
FROM amendment a
JOIN author au ON au.id = a.author_id
LEFT JOIN LATERAL mandate_for_amendment(au.person_id, au.house, a.year) mm ON true
"""

# Read-side display rule for supplier names: drop 12+ digit runs (a CNPJ or code glued to the
# name, optionally after "CNPJ"/"CNPJ:") and collapse spaces; a name that is only digits (the
# source gave no name, only the CNPJ) is kept as is.
SUPPLIER_DISPLAY_NAME = r"""
CREATE FUNCTION supplier_display_name(canonical_name text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
AS $$
    SELECT coalesce(
        nullif(btrim(regexp_replace(
            regexp_replace(canonical_name, '(\mCNPJ\M\s*:?\s*)?[0-9]{12,}', ' ', 'g'), '\s+', ' ', 'g'),
            ' -:/'), ''),
        canonical_name)
$$
"""

# ADR-022 CC-2: graph suppliers are named companies, public entities and named airlines without
# CNPJ; never Banco do Brasil (payment intermediary, ADR-021 §6), unidentified or individual aggregates.
SUPPLIER_GRAPH_ELIGIBLE = """
CREATE FUNCTION supplier_graph_eligible(kind text, cnpj text) RETURNS boolean
LANGUAGE sql IMMUTABLE PARALLEL SAFE
AS $$
    SELECT kind IN ('company', 'public_entity', 'airline_no_cnpj') AND cnpj IS DISTINCT FROM '00000000000191'
$$
"""

# Unified money per supplier from both v2 facts, signed (refunds/estornos included). A payer is a
# person (an author person or a quota mandate's person: one person across houses counts once), a
# non-person author, or a quota holder label without mandate (leadership rows).
SUPPLIER_TOTALS = """
CREATE MATERIALIZED VIEW supplier_totals AS
WITH amendment_side AS (
    SELECT p.beneficiary_supplier_id AS supplier_id,
           sum(p.value_brl) AS amendment_brl,
           count(*) AS amendment_payment_count,
           array_agg(DISTINCT p.type ORDER BY p.type) AS amendment_types,
           array_agg(DISTINCT extract(year FROM p.payment_month)::integer
                     ORDER BY extract(year FROM p.payment_month)::integer) AS amendment_years,
           min(p.payment_month) AS first_payment_month,
           max(p.payment_month) AS last_payment_month
    FROM amendment_payment p
    GROUP BY p.beneficiary_supplier_id
), quota_side AS (
    SELECT q.supplier_id,
           sum(q.net_brl) AS quota_brl,
           coalesce(sum(q.net_brl) FILTER (WHERE q.house = 'camara'), 0) AS quota_camara_brl,
           coalesce(sum(q.net_brl) FILTER (WHERE q.house = 'senado'), 0) AS quota_senado_brl,
           count(*) AS quota_expense_count,
           array_agg(DISTINCT q.year ORDER BY q.year) AS quota_years
    FROM quota_expense q
    GROUP BY q.supplier_id
), payers AS (
    SELECT DISTINCT p.beneficiary_supplier_id AS supplier_id, 'amendment' AS side,
           coalesce('person:' || au.person_id, 'author:' || au.id) AS payer
    FROM amendment_payment p
    JOIN amendment a ON a.id = p.amendment_id
    JOIN author au ON au.id = a.author_id
    UNION
    SELECT DISTINCT q.supplier_id, 'quota',
           coalesce('person:' || m.person_id, 'holder:' || q.house || ':' || q.holder_label)
    FROM quota_expense q
    LEFT JOIN mandate m ON m.id = q.mandate_id
), payer_counts AS (
    SELECT supplier_id,
           count(DISTINCT payer) AS payer_count,
           count(*) FILTER (WHERE side = 'amendment') AS amendment_payer_count,
           count(*) FILTER (WHERE side = 'quota') AS quota_payer_count
    FROM payers
    GROUP BY supplier_id
)
SELECT s.id AS supplier_id,
       s.natural_key,
       s.cnpj,
       s.kind,
       supplier_display_name(s.canonical_name) AS name,
       s.uf,
       s.municipality,
       coalesce(a.amendment_brl, 0)::numeric(18, 2) AS amendment_brl,
       coalesce(q.quota_brl, 0)::numeric(18, 2) AS quota_brl,
       coalesce(q.quota_camara_brl, 0)::numeric(18, 2) AS quota_camara_brl,
       coalesce(q.quota_senado_brl, 0)::numeric(18, 2) AS quota_senado_brl,
       (coalesce(a.amendment_brl, 0) + coalesce(q.quota_brl, 0))::numeric(18, 2) AS total_brl,
       coalesce(a.amendment_payment_count, 0) AS amendment_payment_count,
       coalesce(q.quota_expense_count, 0) AS quota_expense_count,
       pc.payer_count,
       pc.amendment_payer_count,
       pc.quota_payer_count,
       pc.payer_count > 1 AS is_shared,
       supplier_graph_eligible(s.kind, s.cnpj) AS graph_eligible,
       coalesce(a.amendment_types, '{}') AS amendment_types,
       coalesce(a.amendment_years, '{}') AS amendment_years,
       coalesce(q.quota_years, '{}') AS quota_years,
       a.first_payment_month,
       a.last_payment_month
FROM supplier s
JOIN payer_counts pc ON pc.supplier_id = s.id
LEFT JOIN amendment_side a ON a.supplier_id = s.id
LEFT JOIN quota_side q ON q.supplier_id = s.id
"""

# The person's latest mandate (latest start, then legislature, then id), for list labels and
# filters (party/UF come from the displayed mandate, never from a beneficiary); houses = every
# house the person sat in.
PERSON_CURRENT_MANDATE = """
CREATE MATERIALIZED VIEW person_current_mandate AS
SELECT DISTINCT ON (m.person_id)
       m.person_id,
       m.id AS mandate_id,
       m.house,
       m.legislature,
       m.party,
       m.uf,
       coalesce(m.display_name, p.display_name) AS display_name,
       m.start_date,
       m.end_date,
       h.houses
FROM mandate m
JOIN person p ON p.id = m.person_id
JOIN (SELECT person_id, array_agg(DISTINCT house ORDER BY house) AS houses FROM mandate GROUP BY person_id) h
  ON h.person_id = m.person_id
ORDER BY m.person_id, m.start_date DESC NULLS LAST, m.legislature DESC, m.id DESC
"""


def upgrade() -> None:
    # Only EX-PARLAMENTAR successor rows carry a person (444 of 652,408 payments, 2020-2026 load): partial.
    op.execute(
        "CREATE INDEX idx_amendment_payment_indicated_by ON amendment_payment (indicated_by_person_id) "
        "WHERE indicated_by_person_id IS NOT NULL"
    )
    op.execute(AMENDMENT_PROPOSAL_DATE)
    op.execute(MANDATE_FOR_AMENDMENT)
    op.execute(AMENDMENT_MANDATE_VIEW)
    op.execute(SUPPLIER_DISPLAY_NAME)
    op.execute(SUPPLIER_GRAPH_ELIGIBLE)

    op.execute(SUPPLIER_TOTALS)
    op.execute("CREATE UNIQUE INDEX uq_supplier_totals_supplier ON supplier_totals (supplier_id)")
    op.execute("CREATE UNIQUE INDEX uq_supplier_totals_cnpj ON supplier_totals (cnpj) WHERE cnpj IS NOT NULL")
    op.execute("CREATE INDEX idx_supplier_totals_total ON supplier_totals (total_brl DESC, supplier_id)")
    op.execute("CREATE INDEX idx_supplier_totals_payers ON supplier_totals (payer_count DESC, supplier_id)")
    op.execute(
        "CREATE INDEX idx_supplier_totals_name_unaccent_trgm ON supplier_totals "
        "USING gin (upper(immutable_unaccent(name)) gin_trgm_ops)"
    )

    op.execute(PERSON_CURRENT_MANDATE)
    op.execute("CREATE UNIQUE INDEX uq_person_current_mandate_person ON person_current_mandate (person_id)")
    op.execute("CREATE INDEX idx_person_current_mandate_filters ON person_current_mandate (house, uf, party)")
    op.execute(
        "CREATE INDEX idx_person_current_mandate_name_unaccent_trgm ON person_current_mandate "
        "USING gin (upper(immutable_unaccent(display_name)) gin_trgm_ops)"
    )


def downgrade() -> None:
    op.execute("DROP MATERIALIZED VIEW person_current_mandate")
    op.execute("DROP MATERIALIZED VIEW supplier_totals")
    op.execute("DROP FUNCTION supplier_graph_eligible(text, text)")
    op.execute("DROP FUNCTION supplier_display_name(text)")
    op.execute("DROP VIEW amendment_mandate")
    op.execute("DROP FUNCTION mandate_for_amendment(integer, text, integer)")
    op.execute("DROP FUNCTION amendment_proposal_date(integer)")
    op.execute("DROP INDEX idx_amendment_payment_indicated_by")
