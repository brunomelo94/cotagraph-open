"""indicator `inicio_recente` ("Fornecedor com início de atividade recente", exploration signal S5): the
materialised view `indicator_inicio_recente`, on the real opening dates of the Receita Federal registry
(migration 018, ADR-028). It replaces the CNPJ-prefix proxy that migration 016 deliberately did not ship (a
CNPJ prefix is not an opening date). Derived read model only: no fact table changes. Refreshed by
`pipelines/v2_read_model.py` after the other indicator views (it reads the facts and `supplier_registry`);
the thresholds below are the constants the UI shows and `docs/data/indicators_methodology.md` documents.

The rule (grain: supplier; the same exclusions as every indicator view, ADR-024 section 2):
- the supplier is a `company`, graph-eligible (`supplier_graph_eligible`: never an individual aggregate, an
  unidentified beneficiary or the payment intermediary) and in the registry with an `opening_date`;
- its legal-nature group is `for_profit`, read from the CGU nature of the supplier and, when the supplier
  carries none (quota-only suppliers), from the registry nature (`supplier.legal_nature` stays the CGU's,
  ADR-028 section 2: the registry is read, never written back);
- its FIRST amendment or quota payment (any loaded year) is in a month that begins on or after the opening
  month and at most 365 days after `opening_date`. A first payment before the opening month means the opening
  date cannot describe this supplier (a re-registered or reused CNPJ), so the supplier is not listed;
- the payments whose month begins within 365 days of the opening date add up to at least R$ 80,000 (signed
  BRL: amendment payments plus net quota expenses).

Payments are monthly facts: an amendment payment carries its `payment_month`, a quota expense its year and
month, so every payment is dated by the first day of its month and `days_to_first_payment` is that day minus
the opening date (zero for a payment in the opening month). `payer_count` is the distinct payers inside the
window: persons (one person across houses and across amendments and quota counts once) and collective
authors; unresolved and unknown authors and quota rows without a mandate (leadership labels) are not payers
(common rule, ADR-024 section 2). `years` are the payment years of the window (the year filter).

Revision ID: 019
Revises: 018
Create Date: 2026-11-15
"""
from typing import Sequence, Union

from alembic import op

revision: str = "019"
down_revision: Union[str, None] = "018"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INICIO_RECENTE = """
CREATE MATERIALIZED VIEW indicator_inicio_recente AS
WITH candidate AS (
    SELECT s.id AS supplier_id, r.opening_date,
           legal_nature_group(coalesce(s.legal_nature, r.legal_nature), s.kind) AS legal_nature_group,
           coalesce(s.uf, r.uf)::character(2) AS supplier_uf
    FROM supplier_registry r
    JOIN supplier s ON s.id = r.supplier_id
    WHERE r.opening_date IS NOT NULL
      AND s.kind = 'company' AND supplier_graph_eligible(s.kind, s.cnpj)
      AND legal_nature_group(coalesce(s.legal_nature, r.legal_nature), s.kind) = 'for_profit'
), payment AS (
    SELECT ap.beneficiary_supplier_id AS supplier_id, ap.payment_month AS month,
           ap.value_brl AS amendment_brl, 0::numeric AS quota_brl,
           CASE WHEN au.person_id IS NOT NULL THEN 'person_' || au.person_id
                WHEN au.kind IN ('bancada', 'comissao', 'relator') THEN 'author_' || au.id END AS payer_key
    FROM amendment_payment ap
    JOIN amendment a ON a.id = ap.amendment_id
    JOIN author au ON au.id = a.author_id
    UNION ALL
    SELECT q.supplier_id, make_date(q.year, q.month, 1), 0::numeric, q.net_brl,
           CASE WHEN m.person_id IS NOT NULL THEN 'person_' || m.person_id END
    FROM quota_expense q
    LEFT JOIN mandate m ON m.id = q.mandate_id
    WHERE q.month IS NOT NULL
), first_payment AS (
    SELECT p.supplier_id, min(p.month) AS first_month
    FROM payment p
    JOIN candidate c ON c.supplier_id = p.supplier_id
    GROUP BY p.supplier_id
), window_total AS (
    SELECT c.supplier_id,
           sum(p.amendment_brl) AS amendment_brl,
           sum(p.quota_brl) AS quota_brl,
           count(DISTINCT p.payer_key) AS payer_count,
           array_agg(DISTINCT extract(year FROM p.month)::integer
                     ORDER BY extract(year FROM p.month)::integer) AS years
    FROM candidate c
    JOIN first_payment f ON f.supplier_id = c.supplier_id
    JOIN payment p ON p.supplier_id = c.supplier_id
    WHERE f.first_month >= date_trunc('month', c.opening_date)::date
      AND f.first_month <= c.opening_date + 365
      AND p.month <= c.opening_date + 365
    GROUP BY c.supplier_id
    HAVING sum(p.amendment_brl) + sum(p.quota_brl) >= 80000
)
SELECT 'supplier_' || c.supplier_id AS row_key,
       (row_number() OVER (ORDER BY w.amendment_brl + w.quota_brl DESC, c.supplier_id))::integer AS rank,
       c.supplier_id,
       c.legal_nature_group,
       c.supplier_uf,
       c.opening_date,
       f.first_month AS first_payment_month,
       greatest(f.first_month - c.opening_date, 0)::integer AS days_to_first_payment,
       w.amendment_brl::numeric(18, 2) AS amendment_brl,
       w.quota_brl::numeric(18, 2) AS quota_brl,
       (w.amendment_brl + w.quota_brl)::numeric(18, 2) AS total_brl,
       w.payer_count,
       w.years
FROM candidate c
JOIN first_payment f ON f.supplier_id = c.supplier_id
JOIN window_total w ON w.supplier_id = c.supplier_id
"""


def upgrade() -> None:
    op.execute(INICIO_RECENTE)
    op.execute("CREATE UNIQUE INDEX uq_indicator_inicio_recente_row_key ON indicator_inicio_recente (row_key)")


def downgrade() -> None:
    op.execute("DROP MATERIALIZED VIEW indicator_inicio_recente")
