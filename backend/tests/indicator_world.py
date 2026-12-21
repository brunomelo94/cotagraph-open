"""Indicator sentinel world (migration 016, ADR-024), seeded on top of `v2_sentinels.seed_v2_world`.

A separate module so the existing sentinel world (and every assertion on its exact numbers) stays
untouched. It follows the same sentinel conventions as `v2_sentinels` / `ingestion/tests/conftest.py`
(so either suite's cleanup can remove it): ZZTEST person names, mandate / author codes starting with
'99907', supplier CNPJs starting with '999070', amendment year 2099 (payments may fall in 2097-2099),
payment / quota source_file starting with 'TEST-'.

Every threshold of the nine indicators is exercised by one supplier (or person) that passes and by
others that fail for exactly one reason. Keys below are test handles; the expected rows are listed in
`tests/test_migration_016.py` (and in `test_migration_019.py` / `test_migration_022.py` for the later views).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import text

SOURCE_FILE = "TEST-backend-indicators"
SEL = "Sociedade Empresária Limitada"

# key: (name, house, member id, legislature, start, end, party, uf, parliamentary name)
PERSONS = {
    "dep": "ZZTEST IND DEPUTADO",
    "sen": "ZZTEST IND SENADOR",
    "senba": "ZZTEST IND SENADORA BAHIA",
    "cross": "ZZTEST IND CRUZADO",
}
MANDATES = {
    "dep": ("dep", "camara", "9990701", 99, date(2095, 2, 1), date(2099, 1, 31), "PX", "BA", "ZZTEST IND DEP"),
    "sen": ("sen", "senado", "9990702", 99, date(2095, 2, 1), date(2103, 1, 31), "PY", "ES", "ZZTEST IND SEN"),
    "senba": ("senba", "senado", "9990703", 99, date(2095, 2, 1), date(2103, 1, 31), "PZ", "BA", "ZZTEST IND SENBA"),
    "cross_cam": ("cross", "camara", "9990704", 98, date(2091, 2, 1), date(2095, 1, 31), "PX", "SP", "ZZTEST IND CRUZ"),
    "cross_sen": ("cross", "senado", "9990705", 99, date(2095, 2, 1), date(2103, 1, 31), "PY", "ES", "ZZTEST IND CRUZ"),
}
# key: (kind, siop code, person, house, uf)
AUTHORS = {
    "dep": ("deputy", "9990701", "dep", "camara", None),
    "sen": ("senator", "9990702", "sen", "senado", None),
    "cross_cam": ("deputy", "9990704", "cross", "camara", None),
    "cross_sen": ("senator", "9990705", "cross", "senado", None),
    "unres": ("person_unresolved", "9990706", None, None, None),
    "bancada": ("bancada", "9990707", None, None, "BA"),
    "comissao": ("comissao", "9990708", None, None, None),
}
# key: (author, amendment type)
AMENDMENTS = {
    "dep": ("dep", "finalidade_definida"),
    "sen": ("sen", "transferencia_especial"),
    "cross_cam": ("cross_cam", "finalidade_definida"),
    "cross_sen": ("cross_sen", "transferencia_especial"),
    "unres": ("unres", "finalidade_definida"),
    "bancada": ("bancada", "bancada"),
    "comissao": ("comissao", "comissao"),
    "dep_dc": ("dep", "finalidade_definida"),   # dirigente_comum: the deputy's amendment with a convênio (dc_a)
}
# key: (kind, legal nature, uf)
SUPPLIERS = {
    "ov": ("company", SEL, "BA"),               # sobreposicao: passes
    "ov_small": ("company", SEL, "BA"),         # amendment side below 5,000
    "ov_pub": ("public_entity", "Município", "BA"),  # not a company
    "ov_crowd": ("company", SEL, "BA"),         # six quota payers (> 5)
    "cap": ("company", SEL, "SP"),              # autor_unico + fora_da_uf
    "loc": ("company", SEL, "BA"),              # autor_unico, same UF as the author
    "split": ("company", "Sociedade Anônima Fechada", "BA"),  # two authors 50/50
    "ngo": ("company", "Associação Privada", "SP"),           # not for-profit
    "col": ("company", SEL, "BA"),              # funded by a bancada only
    "unres_sup": ("company", SEL, "SP"),        # funded by an unresolved author only
    "xh": ("company", SEL, "BA"),               # one person holding two authors (both houses)
    "st": ("public_entity", "Estado ou Distrito Federal", "BA"),                 # concentracao_coletiva
    "st_split": ("public_entity", "Município", "ES"),                            # bancada 50 %
    "st_com": ("public_entity", "Autarquia Estadual ou do Distrito Federal", "BA"),  # comissao 100 %
    "fund": ("public_entity", "Município", "ES"),                                # concentracao_autor
    "rec": ("company", SEL, "BA"),              # recorrencia: person author, three years
    "rec_col": ("public_entity", "Município", "BA"),   # recorrencia: collective author, three years
    "rec_two": ("company", SEL, "BA"),          # two years only
    "cs": ("company", None, None),              # cota_compartilhada: BA deputy + BA senator
    "cs_uf": ("company", None, None),           # two UFs
    "cs_small": ("company", None, None),        # below 100,000
    "cs_pub": ("public_entity", None, None),    # not a company
    "indiv_x": ("individual_aggregate", None, None),  # never ranked
    # inicio_recente (migration 019): the registry rows below give each an opening date; amounts stay under every
    # other indicator's threshold so these suppliers appear in no other view.
    "rc_new": ("company", SEL, "BA"),           # opened 100 days before its first payment: passes
    "rc_old": ("company", SEL, "BA"),           # opened 400 days before: first payment outside 365 days
    "rc_small": ("company", SEL, "BA"),         # opened 100 days before, but under R$ 80,000 in 12 months
    "rc_ngo": ("company", "Associação Privada", "BA"),   # not for-profit
    "rc_quota": ("company", None, None),        # quota only: nature and UF come from the registry
    "rc_mix": ("company", SEL, "BA"),           # R$ 50,000 amendments + R$ 36,000 quota: only together >= 80,000
    "rc_before": ("company", SEL, "BA"),        # a payment before the opening date
    "rc_noreg": ("company", SEL, "BA"),         # not in the Receita release
    # dirigente_comum (migration 022): pairs of suppliers sharing a natural person of the QSA; every amount stays
    # under the other indicators' thresholds (and in years / suppliers they do not measure).
    "dc_a": ("company", SEL, "BA"),             # with dc_b: passes (convênio here, so the group is "misto")
    "dc_b": ("company", SEL, "BA"),
    "dc_late1": ("company", SEL, "BA"),         # with dc_late2: the partner entered dc_late2 after the payment
    "dc_late2": ("company", SEL, "BA"),
    "dc_stem1": ("company", SEL, "BA"),         # with dc_stem2: same name stem (R1, same group)
    "dc_stem2": ("company", SEL, "BA"),
    "dc_corp1": ("company", SEL, "BA"),         # with dc_corp2: a common legal-entity partner (R1, same group)
    "dc_corp2": ("company", SEL, "BA"),
    "dc_apae": ("company", "Associação Privada", "BA"),   # with dc_net: an APAE (R2, federated network)
    "dc_net": ("company", SEL, "BA"),
    "dc_cam": ("company", SEL, "ES"),           # with dc_sen: one person paying through both houses' authors
    "dc_sen": ("company", SEL, "ES"),
}
# key: (opening date, registry legal nature, registry uf); `rc_noreg` has no registry row. The first payment of
# every key is month 2099-03 (first day 2099-03-01): 100 days after 2098-11-21, 400 days after 2098-01-25.
REGISTRY_SNAPSHOT = "TEST-2099-10"
REGISTRY = {
    "rc_new": (date(2098, 11, 21), SEL, "BA"),
    "rc_old": (date(2098, 1, 25), SEL, "BA"),
    "rc_small": (date(2098, 11, 21), SEL, "BA"),
    "rc_ngo": (date(2098, 11, 21), "Associação Privada", "BA"),
    "rc_quota": (date(2098, 11, 21), SEL, "BA"),
    "rc_mix": (date(2098, 11, 21), SEL, "BA"),
    "rc_before": (date(2099, 4, 10), SEL, "BA"),
    **{key: (date(2000, 1, 1), SUPPLIERS[key][1], SUPPLIERS[key][2]) for key in SUPPLIERS if key.startswith("dc_")},
}
# Registry legal names (the dirigente_comum rules R1 and R2 read them); every other key is `ZZTEST IND <KEY> LTDA`.
LEGAL_NAMES = {
    "dc_a": "ALFA OBRAS ZZTEST LTDA", "dc_b": "BRAVO EVENTOS ZZTEST LTDA",
    "dc_late1": "CHARLIE SERVICOS ZZTEST LTDA", "dc_late2": "DELTA SERVICOS ZZTEST LTDA",
    "dc_stem1": "GAMA VEICULOS ZZTEST LTDA", "dc_stem2": "GAMA AUTOMOVEIS ZZTEST LTDA",
    "dc_corp1": "INDIGO OBRAS ZZTEST LTDA", "dc_corp2": "JULIETA SERVICOS ZZTEST LTDA",
    "dc_apae": "APAE DE ZZTEST", "dc_net": "KILO SERVICOS ZZTEST LTDA",
    "dc_cam": "LIMA OBRAS ZZTEST LTDA", "dc_sen": "MIKE EVENTOS ZZTEST LTDA",
}
# dirigente_comum: QSA rows (supplier, kind, name, masked document or CNPJ root, entry date). Every payment of the
# dc_* suppliers is in month 2099-03, so an entry up to 2099-03-31 is "on or before the first payment".
PARTNERS = [
    ("dc_a", "natural_person", "ZZTEST SOCIO UM", "***990701**", date(2090, 1, 1)),
    ("dc_b", "natural_person", "ZZTEST SOCIO UM", "***990701**", date(2090, 1, 1)),
    ("dc_a", "natural_person", "ZZTEST SOCIO DOIS", "***990702**", date(2090, 1, 1)),
    ("dc_b", "natural_person", "ZZTEST SOCIO DOIS", "***990702**", date(2099, 3, 20)),   # same month: passes
    ("dc_a", "natural_person", "ZZTEST SOCIO TRES", "***990703**", date(2090, 1, 1)),
    ("dc_b", "natural_person", "ZZTEST SOCIO TRES", "***990703**", date(2099, 4, 2)),    # after: not counted
    ("dc_b", "natural_person", "ZZTEST SOCIO UM", "***990709**", date(2090, 1, 1)),      # a homonym, another person
    ("dc_a", "natural_person", "ZZTEST SOCIO SEM DOCUMENTO", None, date(2090, 1, 1)),
    ("dc_b", "natural_person", "ZZTEST SOCIO SEM DOCUMENTO", None, date(2090, 1, 1)),
    ("dc_late1", "natural_person", "ZZTEST SOCIO QUATRO", "***990704**", date(2090, 1, 1)),
    ("dc_late2", "natural_person", "ZZTEST SOCIO QUATRO", "***990704**", date(2099, 4, 2)),
    ("dc_stem1", "natural_person", "ZZTEST SOCIO SEIS", "***990706**", date(2090, 1, 1)),
    ("dc_stem2", "natural_person", "ZZTEST SOCIO SEIS", "***990706**", date(2090, 1, 1)),
    ("dc_corp1", "natural_person", "ZZTEST SOCIO SETE", "***990707**", date(2090, 1, 1)),
    ("dc_corp2", "natural_person", "ZZTEST SOCIO SETE", "***990707**", date(2090, 1, 1)),
    ("dc_corp1", "legal_entity", "ZZTEST HOLDING SA", "99907099", date(2090, 1, 1)),
    ("dc_corp2", "legal_entity", "ZZTEST HOLDING SA", "99907099", date(2090, 1, 1)),
    ("dc_apae", "natural_person", "ZZTEST SOCIO OITO", "***990708**", date(2090, 1, 1)),
    ("dc_net", "natural_person", "ZZTEST SOCIO OITO", "***990708**", date(2090, 1, 1)),
    ("dc_cam", "natural_person", "ZZTEST SOCIO CINCO", "***990705**", date(2090, 1, 1)),
    ("dc_sen", "natural_person", "ZZTEST SOCIO CINCO", "***990705**", date(2090, 1, 1)),
]
# dirigente_comum: (amendment, convênio number, convenente supplier) - the deputy's convênio names dc_a, not dc_b.
CONVENIOS = [("dep_dc", "999993", "dc_a")]
# (amendment, supplier, "year-month", value)
PAYMENTS = [
    ("dep", "ov", "2099-03", "8000"), ("dep", "ov_small", "2099-03", "4000"),
    ("dep", "ov_pub", "2099-03", "10000"), ("dep", "ov_crowd", "2099-03", "10000"),
    ("dep", "cap", "2099-03", "600000"), ("dep", "loc", "2099-03", "700000"),
    ("dep", "split", "2099-03", "600000"), ("dep", "ngo", "2099-03", "900000"),
    ("dep", "rec", "2097-05", "200000"), ("dep", "rec", "2098-05", "200000"), ("dep", "rec", "2099-05", "200000"),
    ("dep", "rec_two", "2098-06", "400000"), ("dep", "rec_two", "2099-06", "400000"),
    ("sen", "split", "2099-03", "600000"), ("sen", "st_split", "2099-03", "3000000"),
    ("sen", "fund", "2099-03", "6000000"),
    ("cross_cam", "indiv_x", "2099-03", "8000000"), ("cross_cam", "indiv_x", "2097-03", "300000"),
    ("cross_cam", "indiv_x", "2098-03", "300000"), ("cross_cam", "xh", "2099-03", "300000"),
    ("cross_sen", "ngo", "2099-03", "75000"), ("cross_sen", "xh", "2099-03", "300000"),
    ("unres", "unres_sup", "2099-03", "900000"), ("unres", "unres_sup", "2097-03", "100000"),
    ("unres", "unres_sup", "2098-03", "100000"),
    ("bancada", "col", "2099-03", "800000"), ("bancada", "st", "2099-03", "6000000"),
    ("bancada", "st_split", "2099-03", "3000000"),
    ("bancada", "rec_col", "2097-03", "300000"), ("bancada", "rec_col", "2098-03", "300000"),
    ("bancada", "rec_col", "2099-03", "300000"),
    ("comissao", "st_com", "2099-03", "5000000"),
    # inicio_recente: the window of an opening on 2098-11-21 ends on 2099-11-21, so 2099-12 is outside it
    ("dep", "rc_new", "2099-03", "90000"), ("dep", "rc_new", "2099-09", "5000"), ("dep", "rc_new", "2099-12", "20000"),
    ("dep", "rc_old", "2099-03", "90000"), ("dep", "rc_small", "2099-03", "70000"),
    ("dep", "rc_ngo", "2099-03", "90000"), ("dep", "rc_mix", "2099-03", "50000"),
    ("dep", "rc_before", "2099-03", "90000"), ("dep", "rc_noreg", "2099-03", "90000"),
    # dirigente_comum: dc_a also receives R$ 30,000 from an unresolved author (in the denominator of its share only)
    ("dep_dc", "dc_a", "2099-03", "120000"), ("unres", "dc_a", "2099-03", "30000"),
    ("dep", "dc_b", "2099-03", "60000"),
    ("dep", "dc_late1", "2099-03", "50000"), ("dep", "dc_late2", "2099-03", "50000"),
    ("dep", "dc_stem1", "2099-03", "40000"), ("dep", "dc_stem2", "2099-03", "40000"),
    ("dep", "dc_corp1", "2099-03", "40000"), ("dep", "dc_corp2", "2099-03", "40000"),
    ("dep", "dc_apae", "2099-03", "40000"), ("dep", "dc_net", "2099-03", "40000"),
    ("cross_cam", "dc_cam", "2099-03", "40000"), ("cross_sen", "dc_sen", "2099-03", "30000"),
]
# (house, mandate or None, holder label, supplier, net) - all year 2099
QUOTA = [
    ("camara", "dep", None, "ov", "6000"), ("senado", "sen", None, "ov", "1000"),
    ("camara", "dep", None, "ov_small", "6000"), ("camara", "dep", None, "ov_pub", "10000"),
    *[("camara", None, f"ZZTEST IND LIDERANCA {i}", "ov_crowd", "1000") for i in range(1, 7)],
    ("camara", "dep", None, "cs", "60000"), ("senado", "senba", None, "cs", "60000"),
    ("camara", "dep", None, "cs_uf", "60000"), ("senado", "sen", None, "cs_uf", "60000"),
    ("camara", "dep", None, "cs_small", "30000"), ("senado", "senba", None, "cs_small", "30000"),
    ("camara", "dep", None, "cs_pub", "60000"), ("senado", "senba", None, "cs_pub", "60000"),
    # inicio_recente: quota-only supplier paid by two parliamentarians (85,000 stays under cota_compartilhada's
    # 100,000); six leadership labels (36,000) add to the amendments of rc_mix without being payers
    ("camara", "dep", None, "rc_quota", "45000"), ("senado", "senba", None, "rc_quota", "40000"),
    *[("camara", None, f"ZZTEST IND LIDERANCA {i}", "rc_mix", "6000") for i in range(1, 7)],
]


@dataclass
class IndicatorWorld:
    persons: dict[str, int] = field(default_factory=dict)
    mandates: dict[str, int] = field(default_factory=dict)
    authors: dict[str, int] = field(default_factory=dict)
    amendments: dict[str, int] = field(default_factory=dict)
    suppliers: dict[str, int] = field(default_factory=dict)


def _hash(label: str) -> str:
    return hashlib.sha256(f"backend-indicator-sentinel|{label}".encode()).hexdigest()


def _insert(conn, sql: str, params: dict) -> int:
    return conn.execute(text(sql + " RETURNING id"), params).scalar_one()


def seed_indicator_world(conn) -> IndicatorWorld:
    w = IndicatorWorld()
    for key, name in PERSONS.items():
        w.persons[key] = _insert(conn, (
            "INSERT INTO person (civil_name, civil_name_norm, display_name, birth_date) "
            "VALUES (:n, :n, :n, DATE '1900-01-01')"
        ), {"n": name})
    for key, (person, house, member, leg, start, end, party, uf, name) in MANDATES.items():
        w.mandates[key] = _insert(conn, (
            "INSERT INTO mandate (person_id, house, house_member_id, legislature, start_date, end_date, party, uf, "
            "display_name) VALUES (:p, :h, :m, :l, :s, :e, :party, :uf, :d)"
        ), {"p": w.persons[person], "h": house, "m": member, "l": leg, "s": start, "e": end, "party": party,
            "uf": uf, "d": name})
    for key, (kind, code, person, house, uf) in AUTHORS.items():
        w.authors[key] = _insert(conn, (
            "INSERT INTO author (kind, siop_code, display_name, person_id, house, uf) "
            "VALUES (:k, :c, :d, :p, :h, :uf)"
        ), {"k": kind, "c": code, "d": f"ZZTEST IND AUTOR {key.upper()}", "p": w.persons.get(person), "h": house,
            "uf": uf})
    for i, (key, (kind, nature, uf)) in enumerate(SUPPLIERS.items(), start=1):
        cnpj = f"999070{i:02d}000100" if kind in ("company", "public_entity") else None
        natural = f"cnpj:{cnpj}" if cnpj else f"individual:author:{w.authors['cross_cam']}"
        w.suppliers[key] = _insert(conn, (
            "INSERT INTO supplier (natural_key, kind, cnpj, canonical_name, legal_nature, uf) "
            "VALUES (:nk, :k, :c, :n, :ln, :uf)"
        ), {"nk": natural, "k": kind, "c": cnpj, "n": f"ZZTEST IND {key.upper()} LTDA", "ln": nature, "uf": uf})
    for i, (key, (author, kind)) in enumerate(AMENDMENTS.items(), start=1):
        w.amendments[key] = _insert(conn, (
            "INSERT INTO amendment (code, type, author_id, year) VALUES (:c, :t, :a, 2099)"
        ), {"c": f"ZZTESTIND2099{i:02d}", "t": kind, "a": w.authors[author]})
    for i, (am, sup, month, value) in enumerate(PAYMENTS):
        conn.execute(text(
            "INSERT INTO amendment_payment (amendment_id, type, payment_month, beneficiary_supplier_id, value_brl, "
            "source_file, source_row_hash) VALUES (:a, :t, :m, :s, :v, :f, :h)"
        ), {"a": w.amendments[am], "t": AMENDMENTS[am][1], "m": date.fromisoformat(f"{month}-01"),
            "s": w.suppliers[sup], "v": Decimal(value), "f": SOURCE_FILE, "h": _hash(f"payment{i}")})
    for i, (house, mandate, holder, sup, net) in enumerate(QUOTA):
        conn.execute(text(
            "INSERT INTO quota_expense (house, mandate_id, holder_label, year, month, supplier_id, net_brl, "
            "source_file, source_row_hash) VALUES (:h, :m, :hl, 2099, 3, :s, :n, :f, :rh)"
        ), {"h": house, "m": w.mandates.get(mandate), "hl": holder, "s": w.suppliers[sup], "n": Decimal(net),
            "f": SOURCE_FILE, "rh": _hash(f"quota{i}")})
    for key, (opening, nature, uf) in REGISTRY.items():
        cnpj = f"999070{list(SUPPLIERS).index(key) + 1:02d}000100"
        conn.execute(text(
            "INSERT INTO supplier_registry (supplier_id, cnpj_basico, legal_name, legal_nature, opening_date, uf, "
            "snapshot, source_row_hash) VALUES (:s, :b, :n, :ln, :od, :uf, :snap, :h)"
        ), {"s": w.suppliers[key], "b": cnpj[:8], "n": LEGAL_NAMES.get(key, f"ZZTEST IND {key.upper()} LTDA"),
            "ln": nature, "od": opening, "uf": uf, "snap": REGISTRY_SNAPSHOT, "h": _hash(f"registry-{key}")})
    for i, (sup, kind, name, document, entry) in enumerate(PARTNERS):
        conn.execute(text(
            "INSERT INTO supplier_partner (supplier_id, partner_kind, partner_name, partner_name_norm, "
            "partner_document, qualification_code, qualification, entry_date, snapshot, source_row_hash) "
            "VALUES (:s, :k, :n, :n, :d, '49', 'Sócio-Administrador', :e, :snap, :h)"
        ), {"s": w.suppliers[sup], "k": kind, "n": name, "d": document, "e": entry, "snap": REGISTRY_SNAPSHOT,
            "h": _hash(f"partner{i}")})
    for i, (am, number, sup) in enumerate(CONVENIOS):
        conn.execute(text(
            "INSERT INTO amendment_convenio (amendment_id, convenio_number, type, convenente_name, "
            "convenente_supplier_id, value_brl, source_file, source_row_hash) "
            "VALUES (:a, :n, :t, :cn, :s, 120000, :f, :h)"
        ), {"a": w.amendments[am], "n": number, "t": AMENDMENTS[am][1], "cn": f"ZZTEST IND {sup.upper()} LTDA",
            "s": w.suppliers[sup], "f": SOURCE_FILE, "h": _hash(f"convenio{i}")})
    return w


def cleanup_indicator_world(conn) -> None:
    """Delete only this world's rows (the base sentinel world stays), children first."""
    conn.execute(text("DELETE FROM supplier_registry WHERE supplier_id IN (SELECT id FROM supplier WHERE cnpj LIKE '999070%')"))
    conn.execute(text("DELETE FROM supplier_partner WHERE supplier_id IN (SELECT id FROM supplier WHERE cnpj LIKE '999070%')"))
    conn.execute(text("DELETE FROM amendment_convenio WHERE source_file = :f"), {"f": SOURCE_FILE})
    conn.execute(text("DELETE FROM amendment_payment WHERE source_file = :f"), {"f": SOURCE_FILE})
    conn.execute(text("DELETE FROM amendment WHERE code LIKE 'ZZTESTIND%'"))
    conn.execute(text("DELETE FROM quota_expense WHERE source_file = :f"), {"f": SOURCE_FILE})
    conn.execute(text("DELETE FROM supplier WHERE cnpj LIKE '999070%' OR natural_key LIKE 'individual:author:%' "
                      "AND natural_key IN (SELECT 'individual:author:' || id FROM author WHERE siop_code LIKE '99907%')"))
    conn.execute(text("DELETE FROM author WHERE siop_code LIKE '99907%'"))
    conn.execute(text("DELETE FROM mandate WHERE house_member_id LIKE '99907%'"))
    conn.execute(text("DELETE FROM person WHERE civil_name_norm LIKE 'ZZTEST IND %'"))
