"""Backend v2 sentinel scenario (data foundation v2 read model, migration 012).

Uses the same sentinel conventions as ingestion/tests/conftest.py, so either suite can clean the
other's leftovers and both guards ignore exactly these rows:
- person.civil_name_norm starts with 'ZZTEST'; mandate.house_member_id and author.siop_code start
  with '999'; supplier cnpj starts with '999' or natural_key contains 'ZZTEST' (or is the
  'individual:author:<id>' aggregate of a sentinel author);
- amendment.year = 2099 (codes are 12 digits `2099998NNNNN`, the real format); amendment_payment / quota_expense source_file and
  dataset_partition.partition_key start with 'TEST-'.

Scenario (all money in 2099; mandates in 2091-2103 so proposal dates are easy to read):
- P_DEP: deputy, Câmara mandates 2091-2095 (PV/BA) and 2095-2099 (PT/BA).
- P_SEN: senator, two overlapping Senado mandates (2095-2103 PODE/ES, 2098-2103 NOVO/ES).
- P_CROSS: Câmara 2091-2095 (PSDB/SP), then Senado 2095-2103 (PODE/ES): one person, two authors.
- authors: one per person/house above, plus person_unresolved and a bancada (BA).
- suppliers: shared company (amendments + quota of 4 payers), public entity (estorno), airline
  without CNPJ (quota only), per-author individual aggregate, company with a CNPJ glued to its name.
- identities: Câmara ids for P_DEP (9990601) and P_CROSS (9990603), Senado ids for P_SEN and
  P_CROSS (compatibility URLs, ADR-022 §5).
- Receita registry (ADR-028): `shared` has a registry card and five partners (a natural person's masked document,
  a CNPJ root, a CNPJ, a foreign partner), `glued` a registry card and one partner without a document, `public`
  none; every row has snapshot 'TEST-2099-10', so the guards and the cleanup recognise it.
- v2 graph (`seed_v2_graph`): the projection `pipelines/v2_graph_loader.py` makes of this world under
  `full` (no individual aggregate, no leadership row, no unresolved author: its only payment goes to
  the individual aggregate). Every node name starts with 'ZZTEST'.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import text

SENTINEL_SOURCE_FILE = "TEST-backend-v2"
SENTINEL_AUTHOR = "(siop_code LIKE '999%' OR siop_code LIKE '-999%')"
SENTINEL_MANDATES = "SELECT id FROM mandate WHERE house_member_id LIKE '999%'"
SENTINEL_PERSONS = "SELECT id FROM person WHERE civil_name_norm LIKE 'ZZTEST%'"
REAL_SUPPLIER = (
    "natural_key NOT LIKE '%ZZTEST%' AND (cnpj IS NULL OR cnpj NOT LIKE '999%') "
    f"AND (mandate_id IS NULL OR mandate_id NOT IN ({SENTINEL_MANDATES})) "
    f"AND natural_key NOT IN (SELECT 'individual:author:' || id FROM author WHERE {SENTINEL_AUTHOR})"
)
REAL_V2_SNAPSHOT_SQL = {
    "person": "SELECT count(*) FROM person WHERE civil_name_norm NOT LIKE 'ZZTEST%'",
    "mandate": "SELECT count(*) FROM mandate WHERE house_member_id NOT LIKE '999%'",
    "author": f"SELECT count(*) FROM author WHERE siop_code IS NULL OR NOT {SENTINEL_AUTHOR}",
    "supplier": f"SELECT count(*) FROM supplier WHERE {REAL_SUPPLIER}",
    "amendment": "SELECT count(*) FROM amendment WHERE year <> 2099",
    "amendment_payment": (
        "SELECT count(*) || '|' || coalesce(sum(value_brl), 0) FROM amendment_payment "
        "WHERE source_file NOT LIKE 'TEST-%'"
    ),
    "quota_expense": (
        "SELECT count(*) || '|' || coalesce(sum(net_brl), 0) FROM quota_expense WHERE source_file NOT LIKE 'TEST-%'"
    ),
    "amendment_convenio": "SELECT count(*) FROM amendment_convenio WHERE source_file NOT LIKE 'TEST-%'",
    "supplier_registry": "SELECT count(*) FROM supplier_registry WHERE snapshot NOT LIKE 'TEST-%'",
    "supplier_partner": "SELECT count(*) FROM supplier_partner WHERE snapshot NOT LIKE 'TEST-%'",
    "dataset_partition": "SELECT count(*) FROM dataset_partition WHERE partition_key NOT LIKE 'TEST-%'",
}
INDICATOR_VIEWS = (
    "indicator_sobreposicao", "indicator_autor_unico", "indicator_concentracao_autor",
    "indicator_concentracao_coletiva", "indicator_cota_compartilhada", "indicator_fora_da_uf",
    "indicator_recorrencia", "indicator_inicio_recente", "indicator_dirigente_comum",
)
# Refresh order matters: the indicator views read supplier_totals and person_current_mandate.
READ_MODEL_VIEWS = ("supplier_totals", "person_current_mandate", "person_totals", *INDICATOR_VIEWS)

CNPJ_SHARED = "99906001000100"
CNPJ_PUBLIC = "99906002000100"
CNPJ_GLUED = "99906005000100"


@dataclass
class V2World:
    persons: dict[str, int] = field(default_factory=dict)
    mandates: dict[str, int] = field(default_factory=dict)
    authors: dict[str, int] = field(default_factory=dict)
    amendments: dict[str, int] = field(default_factory=dict)
    amendment_codes: dict[str, str] = field(default_factory=dict)
    suppliers: dict[str, int] = field(default_factory=dict)
    convenios: dict[str, int] = field(default_factory=dict)


def snapshot_real_v2(conn) -> dict[str, object]:
    return {name: conn.execute(text(sql)).scalar_one() for name, sql in REAL_V2_SNAPSHOT_SQL.items()}


def refresh_read_model(conn) -> None:
    """Refresh the read-model materialised views (migrations 012, 013, 016) that exist."""
    for view in READ_MODEL_VIEWS:
        if conn.execute(text("SELECT to_regclass(:v)"), {"v": f"public.{view}"}).scalar() is not None:
            conn.execute(text(f"REFRESH MATERIALIZED VIEW {view}"))


def cleanup_v2_sentinels(conn) -> None:
    """Delete every v2 sentinel row, children first (mirrors ingestion/tests/conftest.py)."""
    conn.execute(text("DELETE FROM supplier_partner WHERE snapshot LIKE 'TEST-%'"))
    conn.execute(text("DELETE FROM supplier_registry WHERE snapshot LIKE 'TEST-%'"))
    conn.execute(text("DELETE FROM amendment_convenio WHERE source_file LIKE 'TEST-%'"))
    conn.execute(text("DELETE FROM amendment_payment WHERE source_file LIKE 'TEST-%'"))
    conn.execute(text("DELETE FROM amendment WHERE year = 2099"))
    conn.execute(text("DELETE FROM quota_expense WHERE source_file LIKE 'TEST-%'"))
    conn.execute(text("DELETE FROM dataset_partition WHERE partition_key LIKE 'TEST-%'"))
    conn.execute(text(f"DELETE FROM supplier WHERE NOT ({REAL_SUPPLIER})"))
    conn.execute(text(f"DELETE FROM author WHERE {SENTINEL_AUTHOR}"))
    conn.execute(text("DELETE FROM identity_review WHERE source_id LIKE '999%'"))
    conn.execute(text(f"DELETE FROM mandate WHERE house_member_id LIKE '999%' OR person_id IN ({SENTINEL_PERSONS})"))
    conn.execute(text(
        f"DELETE FROM person_identity WHERE source_id LIKE '999%' OR person_id IN ({SENTINEL_PERSONS})"
    ))
    conn.execute(text("DELETE FROM person WHERE civil_name_norm LIKE 'ZZTEST%'"))


def _row_hash(label: str) -> str:
    return hashlib.sha256(f"backend-v2-sentinel|{label}".encode()).hexdigest()


def _insert(conn, sql: str, params: dict) -> int:
    return conn.execute(text(sql + " RETURNING id"), params).scalar_one()


PERSONS = {
    "dep": "ZZTEST DEPUTADA UM",
    "sen": "ZZTEST SENADOR DOIS",
    "cross": "ZZTEST CRUZADO TRES",
}
# key: (person, house, member id, legislature, start, end, party, uf, parliamentary name)
MANDATES = {
    "dep_old": ("dep", "camara", "9990601", 98, date(2091, 2, 1), date(2095, 1, 31), "PV", "BA", "ZZTEST DEPUTADA"),
    "dep_new": ("dep", "camara", "9990601", 99, date(2095, 2, 1), date(2099, 1, 31), "PT", "BA", "ZZTEST DEPUTADA"),
    "sen": ("sen", "senado", "9990602", 99, date(2095, 2, 1), date(2103, 1, 31), "PODE", "ES", "ZZTEST SENADOR"),
    "sen_late": ("sen", "senado", "9990612", 99, date(2098, 2, 1), date(2103, 1, 31), "NOVO", "ES", "ZZTEST SENADOR"),
    "cross_cam": ("cross", "camara", "9990603", 98, date(2091, 2, 1), date(2095, 1, 31), "PSDB", "SP", "ZZTEST CRUZADO"),
    "cross_sen": ("cross", "senado", "9990604", 99, date(2095, 2, 1), date(2103, 1, 31), "PODE", "ES", "ZZTEST CRUZADO"),
}
# key: (kind, siop code, person, house, uf)
AUTHORS = {
    "dep": ("deputy", "9990601", "dep", "camara", None),
    "sen": ("senator", "9990602", "sen", "senado", None),
    "cross_cam": ("deputy", "9990603", "cross", "camara", None),
    "cross_sen": ("senator", "9990604", "cross", "senado", None),
    "unres": ("person_unresolved", "9990605", None, None, None),
    "bancada": ("bancada", "9990606", None, None, "BA"),
}
# key: (author, type)
AMENDMENTS = {
    "am_dep": ("dep", "finalidade_definida"),
    "am_bancada": ("bancada", "bancada"),
    "am_sen": ("sen", "transferencia_especial"),
    "am_unres": ("unres", "finalidade_definida"),
    "am_cross_sen": ("cross_sen", "transferencia_especial"),
    "am_cross_cam": ("cross_cam", "finalidade_definida"),
}
# (amendment, supplier, payment month, value)
PAYMENTS = [
    ("am_dep", "shared", date(2099, 3, 1), Decimal("1000000.00")),
    ("am_bancada", "shared", date(2099, 4, 1), Decimal("500000.00")),
    ("am_sen", "public", date(2099, 5, 1), Decimal("250000.00")),
    ("am_sen", "public", date(2099, 6, 1), Decimal("-100.00")),          # estorno
    ("am_unres", "indiv", date(2099, 2, 1), Decimal("10000.00")),
    ("am_cross_sen", "glued", date(2099, 7, 1), Decimal("75000.00")),
    ("am_cross_cam", "public", date(2099, 8, 1), Decimal("20000.00")),
]
# Convênio rows (ADR-023): key: (amendment, convênio number, row type, convenente name, convenente supplier or
# None, object, published date, agreement value). `conv_a` is shared by two amendments (same number and value,
# as in the CGU file); `conv_b` has a non-numeric number, no matched convenente, no object and no date.
CONVENIOS = {
    "conv_a": ("am_dep", "999001", "finalidade_definida", "ZZTEST COMPARTILHADA LTDA", "shared",
               "OBRA ZZTEST A", date(2099, 1, 10), Decimal("55000.00")),
    "conv_b": ("am_dep", "99A002", "finalidade_definida", "ZZTEST PREFEITURA SEM CNPJ", None,
               None, None, Decimal("1200.50")),
    "conv_a_bancada": ("am_bancada", "999001", "bancada", "ZZTEST COMPARTILHADA LTDA", "shared",
                       "OBRA ZZTEST A", date(2099, 1, 10), Decimal("55000.00")),
}
# Receita Federal registry (ADR-028, migration 018). Only `shared` and `glued` have a registry row (`public` is
# the "not in the release" case). Snapshot 'TEST-2099-10' keeps the rows out of the real-data guards.
REGISTRY_SNAPSHOT = "TEST-2099-10"
# key: (legal name, nature code/label, capital, size code/label, headquarters, status code/label, status date,
# opening date, CNAE code/label, secondary CNAEs, uf, municipality code/label)
REGISTRY = {
    "shared": ("ZZTEST COMPARTILHADA COMERCIO LTDA", "2062", "Sociedade Empresária Limitada", Decimal("150000.50"),
               "03", "Empresa de pequeno porte", True, "02", "Ativa", date(2099, 1, 5), date(2090, 3, 14),
               "4711302", "Comércio varejista de mercadorias em geral", ["4712100", "5611201"], "BA",
               "3849", "SALVADOR"),
    "glued": ("ZZTEST GLUED MEI", "2135", "Empresário (Individual)", None, None, None, False, None, None,
              None, None, None, None, None, None, None, None),
}
# (supplier, kind, name, document as published, qualification code/label, entry date). Listed out of entry-date
# order on purpose: the API must order by entry date (NULL last), then name.
PARTNERS = [
    ("shared", "natural_person", "ZZTEST SOCIA TARDIA", "***123456**", "49", "Sócio-Administrador", date(2095, 6, 1)),
    ("shared", "legal_entity", "ZZTEST HOLDING SA", "99906099", "22", "Sócio", date(2090, 3, 14)),
    ("shared", "natural_person", "ZZTEST SOCIO FUNDADOR", "***654321**", "49", "Sócio-Administrador",
     date(2090, 3, 14)),
    ("shared", "foreign", "ZZTEST FOREIGN PARTNER", "***000000**", "22", "Sócio", None),
    ("shared", "legal_entity", "ZZTEST HOLDING FILIAL", "99906099000155", None, None, date(2093, 1, 1)),
    ("glued", "natural_person", "ZZTEST UNICO TITULAR", None, "49", "Sócio-Administrador", date(2099, 2, 1)),
]
# (house, mandate or None, holder label, supplier, net)
QUOTA = [
    ("camara", "dep_new", None, "shared", Decimal("300.00")),
    ("camara", "dep_new", None, "shared", Decimal("-50.00")),            # refund
    ("senado", "cross_sen", None, "shared", Decimal("200.00")),
    ("camara", None, "ZZTEST LIDERANCA", "shared", Decimal("10.00")),    # leadership row, no mandate
    ("senado", "sen", None, "airline", Decimal("1234.56")),
    ("senado", "cross_sen", None, "glued", Decimal("99.99")),
]


# (person, source, source id, official photo URL or None). `cross` has a photo in both houses (its
# current mandate is the Senado one, so that photo must win); `sen` has none (the avatar fallback case).
PHOTO_DEP = "https://www.camara.leg.br/internet/deputado/bandep/9990601.jpg"
PHOTO_CROSS_CAMARA = "https://www.camara.leg.br/internet/deputado/bandep/9990603.jpg"
PHOTO_CROSS_SENADO = "https://www.senado.leg.br/senadores/img/fotos-oficiais/senador9990604.jpg"
IDENTITIES = [
    ("dep", "camara", "9990601", PHOTO_DEP),
    ("cross", "camara", "9990603", PHOTO_CROSS_CAMARA),
    ("sen", "senado", "9990602", None),
    ("cross", "senado", "9990604", PHOTO_CROSS_SENADO),
]


def seed_v2_world(conn) -> V2World:
    w = V2World()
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
    for person, source, source_id, photo in IDENTITIES:
        conn.execute(text(
            "INSERT INTO person_identity (person_id, source, source_id, confidence, method, photo_url) "
            "VALUES (:p, :s, :i, 'exact', 'backend_sentinel', :photo)"
        ), {"p": w.persons[person], "s": source, "i": source_id, "photo": photo})
    for key, (kind, code, person, house, uf) in AUTHORS.items():
        w.authors[key] = _insert(conn, (
            "INSERT INTO author (kind, siop_code, display_name, person_id, house, uf) VALUES (:k, :c, :d, :p, :h, :uf)"
        ), {"k": kind, "c": code, "d": f"ZZTEST AUTOR {key.upper()}", "p": w.persons.get(person),
            "h": house, "uf": uf})
    suppliers = {
        "shared": ("company", f"cnpj:{CNPJ_SHARED}", CNPJ_SHARED, "ZZTEST COMPARTILHADA LTDA"),
        "public": ("public_entity", f"cnpj:{CNPJ_PUBLIC}", CNPJ_PUBLIC, "ZZTEST MUNICIPIO DE TESTE"),
        "airline": ("airline_no_cnpj", "airline:ZZTEST", None, "ZZTEST LINHAS AEREAS"),
        "indiv": ("individual_aggregate", f"individual:author:{w.authors['unres']}", None,
                  "PESSOAS FÍSICAS (AGREGADO)"),
        "glued": ("company", f"cnpj:{CNPJ_GLUED}", CNPJ_GLUED, f"ZZTEST GLUED LTDA CNPJ {CNPJ_GLUED}"),
    }
    for key, (kind, natural, cnpj, name) in suppliers.items():
        w.suppliers[key] = _insert(conn, (
            "INSERT INTO supplier (natural_key, kind, cnpj, canonical_name) VALUES (:nk, :k, :c, :n)"
        ), {"nk": natural, "k": kind, "c": cnpj, "n": name})
    for i, (key, (author, kind)) in enumerate(AMENDMENTS.items(), start=1):
        w.amendments[key] = _insert(conn, (
            "INSERT INTO amendment (code, type, author_id, year) VALUES (:c, :t, :a, 2099)"
        ), {"c": f"2099998{i:05d}", "t": kind, "a": w.authors[author]})
        w.amendment_codes[key] = f"2099998{i:05d}"
    for i, (am, sup, month, value) in enumerate(PAYMENTS):
        conn.execute(text(
            "INSERT INTO amendment_payment (amendment_id, type, payment_month, beneficiary_supplier_id, value_brl, "
            "source_file, source_row_hash) VALUES (:a, :t, :m, :s, :v, :f, :h)"
        ), {"a": w.amendments[am], "t": AMENDMENTS[am][1], "m": month, "s": w.suppliers[sup], "v": value,
            "f": SENTINEL_SOURCE_FILE, "h": _row_hash(f"payment{i}")})
    for key, (am, number, type_, name, sup, obj, published, value) in CONVENIOS.items():
        w.convenios[key] = _insert(conn, (
            "INSERT INTO amendment_convenio (amendment_id, convenio_number, type, convenente_name, "
            "convenente_supplier_id, object_description, function, subfunction, locality, published_date, "
            "value_brl, source_file, source_row_hash) VALUES (:a, :n, :t, :cn, :cs, :o, 'Educação', "
            "'Ensino fundamental', 'ZZTEST CITY - SP', :d, :v, :f, :h)"
        ), {"a": w.amendments[am], "n": number, "t": type_, "cn": name, "cs": w.suppliers.get(sup), "o": obj,
            "d": published, "v": value, "f": SENTINEL_SOURCE_FILE, "h": _row_hash(f"convenio-{key}")})
    for key, (name, nature_code, nature, capital, size_code, size, hq, status_code, status, status_date, opening,
              cnae_code, cnae, secondary, uf, mun_code, mun) in REGISTRY.items():
        conn.execute(text(
            "INSERT INTO supplier_registry (supplier_id, cnpj_basico, legal_name, legal_nature_code, legal_nature, "
            "share_capital_brl, company_size_code, company_size, is_headquarters, registration_status_code, "
            "registration_status, registration_status_date, opening_date, cnae_main_code, cnae_main, "
            "cnae_secondary_codes, uf, municipality_code, municipality, snapshot, source_row_hash) VALUES "
            "(:s, :b, :n, :nc, :nl, :cap, :sc, :sl, :hq, :stc, :stl, :std, :od, :cc, :cl, :sec, :uf, :mc, :ml, "
            ":snap, :h)"
        ), {"s": w.suppliers[key], "b": "999060" + ("01" if key == "shared" else "05"), "n": name, "nc": nature_code,
            "nl": nature, "cap": capital, "sc": size_code, "sl": size, "hq": hq, "stc": status_code, "stl": status,
            "std": status_date, "od": opening, "cc": cnae_code, "cl": cnae, "sec": secondary, "uf": uf,
            "mc": mun_code, "ml": mun, "snap": REGISTRY_SNAPSHOT, "h": _row_hash(f"registry-{key}")})
    for i, (sup, kind, name, document, qual_code, qual, entry) in enumerate(PARTNERS):
        conn.execute(text(
            "INSERT INTO supplier_partner (supplier_id, partner_kind, partner_name, partner_name_norm, "
            "partner_document, qualification_code, qualification, entry_date, snapshot, source_row_hash) VALUES "
            "(:s, :k, :n, :n, :d, :qc, :q, :e, :snap, :h)"
        ), {"s": w.suppliers[sup], "k": kind, "n": name, "d": document, "qc": qual_code, "q": qual, "e": entry,
            "snap": REGISTRY_SNAPSHOT, "h": _row_hash(f"partner{i}")})
    for i, (house, mandate, holder, sup, net) in enumerate(QUOTA):
        conn.execute(text(
            "INSERT INTO quota_expense (house, mandate_id, holder_label, year, month, supplier_id, net_brl, "
            "source_file, source_row_hash) VALUES (:h, :m, :hl, 2099, 3, :s, :n, :f, :rh)"
        ), {"h": house, "m": w.mandates.get(mandate), "hl": holder, "s": w.suppliers[sup], "n": net,
            "f": SENTINEL_SOURCE_FILE, "rh": _row_hash(f"quota{i}")})
    return w


# --- v2 graph projection of the world -------------------------------------------------------------

def cleanup_v2_graph(session) -> None:
    session.run(
        "MATCH (n) WHERE (n:Person OR n:CollectiveAuthor OR n:Supplier) AND n.name STARTS WITH 'ZZTEST' "
        "DETACH DELETE n"
    ).consume()


def count_real_v2_graph(session) -> tuple[int, int]:
    rec = session.run(
        "MATCH (n) WHERE (n:Person OR n:CollectiveAuthor OR n:Supplier) AND NOT coalesce(n.name, '') STARTS WITH 'ZZTEST' "
        "WITH count(n) AS nodes "
        "OPTIONAL MATCH (a)-[r:SENT_AMENDMENT|PAID_VIA_QUOTA]->(b:Supplier) "
        "WHERE NOT coalesce(b.name, '') STARTS WITH 'ZZTEST' "
        "RETURN nodes, count(r) AS rels"
    ).single()
    return rec["nodes"], rec["rels"]


def seed_v2_graph(session, w: V2World) -> None:
    persons = [
        {"person_id": w.persons["dep"], "name": "ZZTEST DEPUTADA", "roles": ["deputy"], "camara_id": 9990601,
         "camara_ids": [9990601], "party": "PT", "uf": "BA", "house": "camara", "houses": ["camara"]},
        {"person_id": w.persons["sen"], "name": "ZZTEST SENADOR", "roles": ["senator"], "camara_id": None,
         "camara_ids": [], "party": "NOVO", "uf": "ES", "house": "senado", "houses": ["senado"]},
        {"person_id": w.persons["cross"], "name": "ZZTEST CRUZADO", "roles": ["deputy", "senator"],
         "camara_id": 9990603, "camara_ids": [9990603], "party": "PODE", "uf": "ES", "house": "senado",
         "houses": ["camara", "senado"]},
    ]
    session.run("UNWIND $rows AS row CREATE (p:Person) SET p = row", rows=persons).consume()
    session.run(
        "CREATE (:CollectiveAuthor {author_id: $id, kind: 'bancada', name: 'ZZTEST AUTOR BANCADA', "
        "display_name: 'ZZTEST AUTOR BANCADA', uf: 'BA', siop_code: '9990606'})",
        id=w.authors["bancada"],
    ).consume()
    suppliers = [
        {"supplier_id": w.suppliers["shared"], "natural_key": f"cnpj:{CNPJ_SHARED}", "cnpj": CNPJ_SHARED,
         "name": "ZZTEST COMPARTILHADA LTDA", "kind": "company", "payer_count": 4},
        {"supplier_id": w.suppliers["public"], "natural_key": f"cnpj:{CNPJ_PUBLIC}", "cnpj": CNPJ_PUBLIC,
         "name": "ZZTEST MUNICIPIO DE TESTE", "kind": "public_entity", "payer_count": 2},
        {"supplier_id": w.suppliers["airline"], "natural_key": "airline:ZZTEST", "cnpj": None,
         "name": "ZZTEST LINHAS AEREAS", "kind": "airline_no_cnpj", "payer_count": 1},
        {"supplier_id": w.suppliers["glued"], "natural_key": f"cnpj:{CNPJ_GLUED}", "cnpj": CNPJ_GLUED,
         "name": "ZZTEST GLUED LTDA", "kind": "company", "payer_count": 1},
    ]
    session.run("UNWIND $rows AS row CREATE (s:Supplier:Beneficiary) SET s = row", rows=suppliers).consume()
    amendment_edges = [  # (label, key prop, key, supplier, value, rows, type)
        ("Person", "person_id", w.persons["dep"], "shared", 1_000_000.0, 1, "finalidade_definida"),
        ("CollectiveAuthor", "author_id", w.authors["bancada"], "shared", 500_000.0, 1, "bancada"),
        ("Person", "person_id", w.persons["sen"], "public", 249_900.0, 2, "transferencia_especial"),
        ("Person", "person_id", w.persons["cross"], "glued", 75_000.0, 1, "transferencia_especial"),
        ("Person", "person_id", w.persons["cross"], "public", 20_000.0, 1, "finalidade_definida"),
    ]
    for label, prop, key, sup, value, rows, type_ in amendment_edges:
        session.run(
            f"MATCH (a:{label} {{{prop}: $key}}), (s:Supplier {{supplier_id: $sid}}) "
            "CREATE (a)-[:SENT_AMENDMENT {value_brl: $v, edge_count: $n, by_type: $by_type, types: [$t], "
            "years: [2099]}]->(s)",
            key=key, sid=w.suppliers[sup], v=value, n=rows, t=type_, by_type=f'{{"{type_}": {value}}}',
        ).consume()
    quota_edges = [  # (person, supplier, net, rows, camara, senado)
        ("dep", "shared", 250.0, 2, 250.0, 0.0),
        ("cross", "shared", 200.0, 1, 0.0, 200.0),
        ("sen", "airline", 1234.56, 1, 0.0, 1234.56),
        ("cross", "glued", 99.99, 1, 0.0, 99.99),
    ]
    for person, sup, value, rows, camara, senado in quota_edges:
        houses = [h for h, v in (("camara", camara), ("senado", senado)) if v]
        session.run(
            "MATCH (p:Person {person_id: $pid}), (s:Supplier {supplier_id: $sid}) "
            "CREATE (p)-[:PAID_VIA_QUOTA {value_brl: $v, expense_count: $n, houses: $houses, years: [2099], "
            "camara_brl: $c, senado_brl: $s}]->(s)",
            pid=w.persons[person], sid=w.suppliers[sup], v=value, n=rows, houses=houses, c=camara, s=senado,
        ).consume()
