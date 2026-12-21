from datetime import date
from decimal import Decimal

import pytest

from pipelines.normalize import (
    RowHasher, clean_supplier_name, csv_line_key, json_line_key, mask_cpf_runs, normalize_civil_name,
    normalize_photo_url, parse_amount, parse_birth_date, parse_mandate_date, parse_source_date, row_hash,
    tokens_match,
)


def test_normalize_civil_name_strips_accents_punctuation_and_spaces():
    assert normalize_civil_name("  José  Antônio D'Ávila-Sá ") == "JOSE ANTONIO D AVILA SA"
    assert normalize_civil_name("Zztest Alfa Ávila da Silva") == "ZZTEST ALFA AVILA DA SILVA"


def test_normalize_civil_name_empty():
    assert normalize_civil_name(None) == ""
    assert normalize_civil_name("   ") == ""


@pytest.mark.parametrize("a, b, expected", [
    # research §3 (a'): the 3 cross-house pairs exact matching misses
    ("MARIA OSMARINA MARINA SILVA VAZ DE LIMA", "MARIA OSMARINA MARINA DA SILVA VAZ DE LIMA", True),
    ("SEBASTIAO MACHADO OLIVEIRA", "SEBASTIAO SIBA MACHADO OLIVEIRA", True),
    # tokens alone match here; only the birth date keeps these people apart (ADR-018)
    ("ALVARO DIAS", "ALVARO COSTA DIAS", True),
    ("ZZTEST", "ZZTEST ALFA", False),          # a single token never matches
    ("JOAO SILVA", "PEDRO SILVA", False),
])
def test_tokens_match(a, b, expected):
    assert tokens_match(a, b) is expected


@pytest.mark.parametrize("raw, expected", [
    ("13347016000117Facebook Servicos Online", "FACEBOOK SERVICOS ONLINE"),
    ("20132Telefonica do Brasil S/A - VIVO", "TELEFONICA DO BRASIL S/A - VIVO"),
    ("-ENERGISA MT", "ENERGISA MT"),
    ("3M DO BRASIL", "3M DO BRASIL"),            # short leading digits are part of the name
    ("  Posto   Ipiranga ", "POSTO IPIRANGA"),
    ("12345", "12345"),                          # nothing left after cleaning -> keep the raw value
    (None, ""),
])
def test_clean_supplier_name(raw, expected):
    assert clean_supplier_name(raw) == expected


@pytest.mark.parametrize("raw, expected", [
    ("1.200,50", Decimal("1200.50")),
    ("-2113.91", Decimal("-2113.91")),
    ("1467", Decimal("1467.00")),
    (1115, Decimal("1115.00")),
    (-382.94, Decimal("-382.94")),
    ("", None),
    (None, None),
])
def test_parse_amount(raw, expected):
    assert parse_amount(raw) == expected


@pytest.mark.parametrize("raw", ["abc", "NaN", "1,2,3"])
def test_parse_amount_rejects_garbage(raw):
    with pytest.raises(ValueError):
        parse_amount(raw)


@pytest.mark.parametrize("raw, expected", [
    ("2025-03-28T12:00:00", date(2025, 3, 28)),
    ("2002-06-25", date(2002, 6, 25)),           # odd but valid: kept
    ("0000-00-00T00:00:00", None),
    ("0202-05-10", None),                        # year outside [1990, 2100]
    ("", None),
    (None, None),
])
def test_parse_source_date(raw, expected):
    assert parse_source_date(raw) == expected


@pytest.mark.parametrize("raw, expected", [
    ("1900-01-02", date(1900, 1, 2)),            # sentinel birth dates must survive
    ("1951-06-15", date(1951, 6, 15)),
    ("1951-06-15T00:00:00", date(1951, 6, 15)),
    ("1899-12-31", None),                        # before the plausible range
    ("2999-01-01", None),                        # future
    ("0000-00-00", None),
    ("garbage", None),
    ("", None),
    (None, None),
])
def test_parse_birth_date(raw, expected):
    assert parse_birth_date(raw) == expected


def test_row_hash_is_stable_and_depends_on_file_and_ordinal():
    h = row_hash("Ano-2025.csv.zip", "a\x1fb")
    assert len(h) == 64 and h == row_hash("Ano-2025.csv.zip", "a\x1fb")
    assert h != row_hash("Ano-2024.csv.zip", "a\x1fb")
    assert h != row_hash("Ano-2025.csv.zip", "a\x1fb", 1)


def test_row_hasher_gives_duplicates_ordinals_and_counts_them():
    hasher = RowHasher("f.csv")
    first, second, other = hasher("x"), hasher("x"), hasher("y")
    assert first == row_hash("f.csv", "x")
    assert second == row_hash("f.csv", "x", 1)
    assert other == row_hash("f.csv", "y")
    assert hasher.duplicates == 1


def test_line_keys():
    assert csv_line_key({"b": " 2 ", "a": "1", "c": None}, ["a", "b", "c"]) == "1\x1f2\x1f"
    assert json_line_key({"b": 1, "a": "x"}) == json_line_key({"a": "x", "b": 1})

def test_cpf_hash():
    from pipelines.normalize import cpf_hash
    import hashlib
    assert cpf_hash("99900000011") == hashlib.sha256(b"99900000011").hexdigest()
    assert cpf_hash("999.000.000-11") == hashlib.sha256(b"99900000011").hexdigest()
    assert cpf_hash("123") is None
    assert cpf_hash(None) is None
    assert cpf_hash("") is None


@pytest.mark.parametrize("raw, expected", [
    ("ZZTEST FULANO 99900000011", "ZZTEST FULANO"),
    ("ZZTEST FULANO 999.000.000-11", "ZZTEST FULANO"),
    ("ZZTEST FULANO - 99900000011", "ZZTEST FULANO"),
    ("99900000011 ZZTEST FULANO", "ZZTEST FULANO"),
    ("ZZTEST A 99900000011 ME", "ZZTEST A ME"),
    ("ZZTEST FULANO 99900000011 - ZZTEST MEI", "ZZTEST FULANO - ZZTEST MEI"),
    ("ZZTEST LTDA 99900001000150", "ZZTEST LTDA 99900001000150"),      # 14-digit CNPJ kept
    ("ZZTEST 999000000112", "ZZTEST 999000000112"),                    # 12 digits kept
    ("ZZTEST 9990000001", "ZZTEST 9990000001"),                        # 10 digits kept
    ("ZZTEST LTDA 99.900.001/0001-50", "ZZTEST LTDA 99.900.001/0001-50"),
    ("ZZTEST S.A.", "ZZTEST S.A."),
    (None, ""),
])
def test_mask_cpf_runs(raw, expected):
    assert mask_cpf_runs(raw) == expected


def test_clean_supplier_name_never_keeps_a_cpf_even_when_the_name_is_only_a_cpf():
    assert clean_supplier_name("ZZTEST FULANO 99900000011") == "ZZTEST FULANO"
    assert clean_supplier_name("99900000011") == ""
    assert clean_supplier_name("99900000011 ZZTEST FULANO 999.000.000-11") == "ZZTEST FULANO"


def test_parse_mandate_date_is_not_clamped_to_the_expense_window():
    assert parse_mandate_date("1995-02-01T00:00:00") == date(1995, 2, 1)
    assert parse_mandate_date("1850-01-01") is None
    assert parse_mandate_date("2150-01-01") is None
    assert parse_mandate_date(None) is None and parse_mandate_date("x") is None


def test_normalize_photo_url_upgrades_to_https_and_keeps_only_official_hosts():
    camara = "https://www.camara.leg.br/internet/deputado/bandep/204379.jpg"
    assert normalize_photo_url(camara) == camara
    assert normalize_photo_url("  http://www.senado.leg.br/senadores/img/fotos-oficiais/senador5672.jpg ") == (
        "https://www.senado.leg.br/senadores/img/fotos-oficiais/senador5672.jpg")
    assert normalize_photo_url("https://legis.senado.leg.br/senadores/fotos-oficiais/5672") is not None


@pytest.mark.parametrize("raw", [
    None, "", "   ", "not a url", "ftp://www.camara.leg.br/x.jpg", "javascript:alert(1)",
    "https://example.com/x.jpg", "https://camara.leg.br.evil.example/x.jpg", "https://evilcamara.leg.br.example/x",
    "https://www.camara.leg.br/" + "a" * 600,
])
def test_normalize_photo_url_rejects_anything_that_is_not_an_official_https_url(raw):
    assert normalize_photo_url(raw) is None
