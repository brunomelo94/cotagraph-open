"""indicator `dirigente_comum` ("Sócio ou dirigente comum a entidades pagas pelo mesmo parlamentar", ADR-031):
the materialised view `indicator_dirigente_comum`, from the indicator pilot #1 of 2026-11-20 (approved by the
owner on 2026-11-28). It reads the QSA of the Receita Federal registry (migration 018, ADR-028) and the amendment
facts. Derived read model only: no fact table changes. Refreshed by `pipelines/v2_read_model.py` with the other
indicator views; the rules below are documented in `docs/data/indicators_methodology.md`.

The rule, in the order the view applies it (grain: parliamentarian x set of entities, all loaded years):
1. **Paid.** A person author (deputy or senator; one person across houses and authors counts once) paid a
   graph-eligible supplier with a CNPJ a positive net amount (signed BRL, every loaded year). The first payment
   month is the first month with a positive payment.
2. **Shared partner.** A natural person of the QSA, keyed by the normalised name **and** the Receita's masked
   document (`***123456**`; a partner without a document is never matched), is in the QSA of at least two
   distinct CNPJ roots paid by the same parliamentarian (a pair). This matches a QSA member to the same QSA
   member of another company only, never to a parliamentarian or any other person (ADR-028 section 7, ADR-031).
3. **Groups.** Pairs collapse into groups: the parliamentarian plus the exact set of entities (a set with
   several shared people is one group).
4. **R1, same group.** A group is left out when every CNPJ root of the set is tied to another root of the set by
   the same name stem (the first word of the registry legal name, after the generic words below, of at least 4
   letters, or the same first two words of at least 6 letters) or by a common legal-entity partner (the two
   roots share a legal-entity partner root, or one root is a partner of the other).
5. **R2, federated or philanthropic network.** A group is left out when one entity's registry legal name is a
   network anchor: APAE, Pestalozzi, Santa Casa / irmandade / misericórdia / hospital / maternidade /
   beneficente, university or support foundation, federation / confederation / union / municipal association /
   consortium, union or central of cooperatives.
6. **Timeline gate.** A pair passes when the person's earliest QSA entry date in every entity of the set is
   before the end of the month of the parliamentarian's first payment to that entity. A group is listed when at
   least one pair passes; `partner_count` counts the pairs that pass (never a name or a document).

Attributes per entity (arrays ordered by the parliamentarian's money, then supplier id): the money paid by the
parliamentarian, the **concentration** (that money over all the amendment money the entity received in the loaded
years, every author included: the common share rule), the **payment path** (`convenio` when an amendment of the
parliamentarian has a convênio whose convenente is the entity, else `direto`: a payment by a federal body whose
supplier comes from its own procurement) and the legal-nature group. The row's `supplier_id` is the lead entity
(the first of the arrays); `share_pct` is the smallest concentration of the set; `payment_path` is `convenio`,
`direto` or `misto`.

Revision ID: 022
Revises: 021
Create Date: 2026-11-28
"""
from typing import Sequence, Union

from alembic import op

revision: str = "022"
down_revision: Union[str, None] = "021"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# R2: network anchors by registry legal name (upper case, accent-free).
NETWORK_ANCHOR = (
    "APAE|PAIS E AMIGOS DOS EXCEPCIONAIS|PESTALOZZI"
    "|SANTA CASA|IRMANDADE|MISERICORDIA|HOSPITAL|MATERNIDADE|BENEFICENTE|BENEFICENCIA"
    "|UNIVERSIT|FUNDACAO DE APOIO|FUNDACAO.*APOIO|FUNDACAO.*(PESQUISA|ENSINO|EXTENSAO|DESENVOLVIMENTO CIENT)"
    "|FEDERACAO|CONFEDERACAO|SINDICATO|ASSOCIACAO DOS MUNICIPIOS|CONSORCIO"
    "|UNIAO DAS COOP|UNIAO NACIONAL DAS COOP|UNIAO NACIONAL DAS ORG|COOPERATIVA CENTRAL|CENTRAL DE COOP"
    "|COOPERATIVA REGIONAL|CENTRAL DAS COOP|CENTRAL DOS ASSENT"
)
# R1: the generic leading words removed before taking the name stem (first word) ...
STEM_PREFIX = (
    r"^((INSTITUTO|ASSOCIACAO|FUNDACAO|SOCIEDADE|COOPERATIVA|CENTRO|UNIAO|FEDERACAO|HOSPITAL|IRMANDADE|CASA"
    r"|GRUPO|COMERCIO|COMERCIAL|EMPRESA|CONCESSIONARIA|POSTO|AUTO|COMPANHIA|REDE|NOSSO|NOVO|NOVA|MORADORES"
    r"|PRODUTORES|AGRICULTORES|LITORAL|SANTA|SAO|ENGENHARIA|ESPORTE|FAMILIARES|AEROPORTO"
    r"|DE|DA|DO|DOS|DAS|E|A|O)\s+)+"
)
# ... and before taking the first two words (catches "M. SOBRAL" x "M SOBRAL E CIA").
STEM2_PREFIX = (
    r"^((INSTITUTO|ASSOCIACAO|FUNDACAO|SOCIEDADE|COOPERATIVA|CENTRO|UNIAO|FEDERACAO|HOSPITAL|IRMANDADE|CASA"
    r"|GRUPO|COMERCIO|EMPRESA|DE|DA|DO|DOS|DAS|E|A|O)\s+)+"
)

DIRIGENTE_COMUM = f"""
CREATE MATERIALIZED VIEW indicator_dirigente_comum AS
WITH paid AS (
    SELECT ap.beneficiary_supplier_id AS supplier_id, au.person_id,
           sum(ap.value_brl) AS paid_brl,
           min(ap.payment_month) FILTER (WHERE ap.value_brl > 0) AS first_month,
           array_agg(DISTINCT extract(year FROM ap.payment_month)::integer) AS years
    FROM amendment_payment ap
    JOIN amendment a ON a.id = ap.amendment_id
    JOIN author au ON au.id = a.author_id
    JOIN supplier s ON s.id = ap.beneficiary_supplier_id
    WHERE au.person_id IS NOT NULL AND s.cnpj IS NOT NULL AND supplier_graph_eligible(s.kind, s.cnpj)
    GROUP BY ap.beneficiary_supplier_id, au.person_id
    HAVING sum(ap.value_brl) > 0
), partner AS (
    SELECT p.supplier_id, p.partner_name_norm AS name_key, p.partner_document AS document_key,
           min(p.entry_date) AS entry_date
    FROM supplier_partner p
    WHERE p.partner_kind = 'natural_person' AND p.partner_document IS NOT NULL
    GROUP BY p.supplier_id, p.partner_name_norm, p.partner_document
), pair AS (
    SELECT pt.name_key, pt.document_key, pd.person_id,
           array_agg(pd.supplier_id ORDER BY pd.supplier_id) AS supplier_ids,
           bool_and(pt.entry_date IS NOT NULL
                    AND pt.entry_date < pd.first_month + interval '1 month') AS timeline_ok
    FROM partner pt
    JOIN paid pd ON pd.supplier_id = pt.supplier_id
    JOIN supplier s ON s.id = pd.supplier_id
    GROUP BY pt.name_key, pt.document_key, pd.person_id
    HAVING count(DISTINCT left(s.cnpj, 8)) >= 2
), grp AS (
    SELECT pr.person_id, pr.supplier_ids, count(*) FILTER (WHERE pr.timeline_ok) AS partner_count
    FROM pair pr
    GROUP BY pr.person_id, pr.supplier_ids
    HAVING bool_or(pr.timeline_ok)
), entity AS (
    SELECT g.person_id, g.supplier_ids, s.id AS supplier_id, left(s.cnpj, 8) AS root,
           coalesce(s.uf, r.uf)::character(2) AS supplier_uf,
           legal_nature_group(coalesce(s.legal_nature, r.legal_nature), s.kind) AS legal_nature_group,
           upper(public.immutable_unaccent(coalesce(r.legal_name, s.canonical_name))) AS un,
           pd.paid_brl, pd.first_month, pd.years
    FROM grp g
    CROSS JOIN LATERAL unnest(g.supplier_ids) AS u(supplier_id)
    JOIN supplier s ON s.id = u.supplier_id
    LEFT JOIN supplier_registry r ON r.supplier_id = s.id
    JOIN paid pd ON pd.supplier_id = s.id AND pd.person_id = g.person_id
), named AS (
    SELECT e.*,
           e.un ~ '{NETWORK_ANCHOR}' AS network_anchor,
           split_part(regexp_replace(e.un, '{STEM_PREFIX}', ''), ' ', 1) AS stem,
           regexp_replace(split_part(regexp_replace(regexp_replace(e.un, '[.,]', '', 'g'), '{STEM2_PREFIX}', ''),
                                     ' E ', 1), '^(\\S+\\s+\\S+).*$', '\\1') AS stem2
    FROM entity e
), corporate AS (
    SELECT DISTINCT left(s.cnpj, 8) AS root, left(p.partner_document, 8) AS parent_root
    FROM supplier_partner p
    JOIN supplier s ON s.id = p.supplier_id
    WHERE p.partner_kind = 'legal_entity' AND p.partner_document IS NOT NULL AND s.cnpj IS NOT NULL
), same_group AS (
    SELECT a.person_id, a.supplier_ids, a.root AS root_a, b.root AS root_b
    FROM named a
    JOIN named b ON b.person_id = a.person_id AND b.supplier_ids = a.supplier_ids AND a.root < b.root
    WHERE (a.stem = b.stem AND length(a.stem) >= 4)
       OR (a.stem2 = b.stem2 AND length(a.stem2) >= 6 AND a.stem2 ~ ' ')
       OR EXISTS (SELECT 1 FROM corporate x JOIN corporate y ON y.parent_root = x.parent_root
                  WHERE x.root = a.root AND y.root = b.root)
       OR EXISTS (SELECT 1 FROM corporate x
                  WHERE (x.root = a.root AND x.parent_root = b.root) OR (x.root = b.root AND x.parent_root = a.root))
), kept AS (
    SELECT n.person_id, n.supplier_ids
    FROM named n
    GROUP BY n.person_id, n.supplier_ids
    HAVING NOT bool_or(n.network_anchor)
       AND NOT bool_and(EXISTS (SELECT 1 FROM same_group l
                                WHERE l.person_id = n.person_id AND l.supplier_ids = n.supplier_ids
                                  AND n.root IN (l.root_a, l.root_b)))
), received AS (
    SELECT ap.beneficiary_supplier_id AS supplier_id, sum(ap.value_brl) AS brl
    FROM amendment_payment ap
    WHERE ap.beneficiary_supplier_id IN (SELECT DISTINCT unnest(k.supplier_ids) FROM kept k)
    GROUP BY ap.beneficiary_supplier_id
), member AS (
    SELECT e.person_id, e.supplier_ids, e.supplier_id, e.root, e.supplier_uf, e.legal_nature_group, e.paid_brl,
           e.first_month, e.years,
           round(e.paid_brl * 100 / nullif(rc.brl, 0), 1) AS share_pct,
           EXISTS (SELECT 1 FROM amendment_convenio c
                   JOIN amendment a ON a.id = c.amendment_id
                   JOIN author au ON au.id = a.author_id
                   WHERE c.convenente_supplier_id = e.supplier_id AND au.person_id = e.person_id) AS has_convenio,
           row_number() OVER (PARTITION BY e.person_id, e.supplier_ids
                              ORDER BY e.paid_brl DESC, e.supplier_id) AS position
    FROM entity e
    JOIN kept k ON k.person_id = e.person_id AND k.supplier_ids = e.supplier_ids
    JOIN received rc ON rc.supplier_id = e.supplier_id
), grouped AS (
    SELECT m.person_id, m.supplier_ids,
           sum(m.paid_brl) AS total_brl,
           min(m.share_pct) AS share_pct,
           min(m.first_month) AS first_payment_month,
           count(*) AS entity_count,
           count(DISTINCT m.root) AS root_count,
           CASE WHEN bool_and(m.has_convenio) THEN 'convenio'
                WHEN bool_or(m.has_convenio) THEN 'misto' ELSE 'direto' END AS payment_path,
           array_agg(DISTINCT m.legal_nature_group ORDER BY m.legal_nature_group) AS legal_nature_groups,
           array_agg(m.supplier_id ORDER BY m.position) AS entity_supplier_ids,
           array_agg(m.paid_brl::numeric(18, 2) ORDER BY m.position) AS entity_paid_brl,
           array_agg(m.share_pct ORDER BY m.position) AS entity_share_pct,
           array_agg(CASE WHEN m.has_convenio THEN 'convenio' ELSE 'direto' END ORDER BY m.position)
               AS entity_payment_paths,
           array_agg(m.legal_nature_group ORDER BY m.position) AS entity_legal_nature_groups
    FROM member m
    GROUP BY m.person_id, m.supplier_ids
), group_years AS (
    SELECT m.person_id, m.supplier_ids, array_agg(DISTINCT y.year ORDER BY y.year) AS years
    FROM member m
    CROSS JOIN LATERAL unnest(m.years) AS y(year)
    GROUP BY m.person_id, m.supplier_ids
)
SELECT 'person_' || g.person_id || '.suppliers_' || array_to_string(g.supplier_ids, '_') AS row_key,
       (row_number() OVER (ORDER BY g.total_brl DESC, g.person_id, g.supplier_ids))::integer AS rank,
       g.person_id,
       lead.supplier_id,
       lead.legal_nature_group,
       g.legal_nature_groups,
       lead.supplier_uf,
       pcm.uf AS author_uf,
       pcm.party,
       pcm.house,
       gy.years,
       g.first_payment_month,
       g.entity_count::integer AS entity_count,
       g.root_count::integer AS root_count,
       k.partner_count::integer AS partner_count,
       g.total_brl::numeric(18, 2) AS total_brl,
       g.share_pct,
       g.payment_path,
       g.entity_supplier_ids,
       g.entity_paid_brl,
       g.entity_share_pct,
       g.entity_payment_paths,
       g.entity_legal_nature_groups
FROM grouped g
JOIN grp k ON k.person_id = g.person_id AND k.supplier_ids = g.supplier_ids
JOIN group_years gy ON gy.person_id = g.person_id AND gy.supplier_ids = g.supplier_ids
JOIN member lead ON lead.person_id = g.person_id AND lead.supplier_ids = g.supplier_ids AND lead.position = 1
LEFT JOIN person_current_mandate pcm ON pcm.person_id = g.person_id
"""


def upgrade() -> None:
    op.execute(DIRIGENTE_COMUM)
    op.execute("CREATE UNIQUE INDEX uq_indicator_dirigente_comum_row_key ON indicator_dirigente_comum (row_key)")


def downgrade() -> None:
    op.execute("DROP MATERIALIZED VIEW indicator_dirigente_comum")
