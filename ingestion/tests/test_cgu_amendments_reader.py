"""CGU single-ZIP reader: latin-1, ';', decimal comma, header guard, types, placeholders (pure)."""
from collections import Counter
from datetime import date
from decimal import Decimal

import pytest

from tests.cgu_fixtures import CONVENIOS_FIXTURE, fixture_text, make_cgu_zip


def test_reads_every_payment_row_of_the_fixture(tmp_path):
    from pipelines.cgu_amendments_reader import iter_payment_rows
    rows = list(iter_payment_rows(make_cgu_zip(tmp_path)))
    assert len(rows) == 17
    assert sum((r.value for r in rows), Decimal("0")) == Decimal("6982589.08")
    assert Counter(r.type for r in rows) == {
        "finalidade_definida": 9, "transferencia_especial": 3, "bancada": 1, "comissao": 3, "relator": 1}


def test_years_filter_and_latin1_names(tmp_path):
    from pipelines.cgu_amendments_reader import iter_payment_rows
    rows = list(iter_payment_rows(make_cgu_zip(tmp_path), years={2099}))
    assert len(rows) == 16 and {r.payment_month.year for r in rows} == {2099}
    first = rows[0]
    assert (first.amendment_code, first.author_code, first.author_name, first.number) == (
        "209999910001", "9991", "ZZTEST ALFA", "0001")
    assert (first.type, first.payment_month, first.value) == ("transferencia_especial", date(2099, 1, 1), Decimal("1500000.00"))
    assert (first.legal_nature, first.beneficiary_type, first.uf, first.municipality) == (
        "Município", "Pessoa Jurídica", "SP", "ZZTEST CITY")
    assert first.amendment_year == 2099


def test_placeholders_become_none_and_synthetic_year_is_the_payment_year(tmp_path):
    from pipelines.cgu_amendments_reader import iter_payment_rows
    rows = list(iter_payment_rows(make_cgu_zip(tmp_path), years={2099}))
    unknown = rows[15]
    assert (unknown.amendment_code, unknown.author_code, unknown.number) == (None, "S/I", None)
    assert (unknown.legal_nature, unknown.beneficiary_type, unknown.uf, unknown.municipality) == (None, None, None, None)
    assert unknown.amendment_year == 2099 and unknown.value == Decimal("12.34")
    generic = rows[12]
    assert (generic.beneficiary_type, generic.uf, generic.municipality) == ("Inscrição Genérica", None, None)
    assert rows[5].value == Decimal("-5000.00") and rows[6].value == Decimal("0.00")


def test_header_change_fails_loudly(tmp_path):
    from pipelines.cgu_amendments_reader import CguFormatError, iter_payment_rows
    text = fixture_text().replace('"Valor Recebido"', '"Valor"', 1)
    with pytest.raises(CguFormatError, match="unexpected header"):
        list(iter_payment_rows(make_cgu_zip(tmp_path, payments=text)))


def test_unknown_type_month_and_dot_decimal_fail_loudly(tmp_path):
    from pipelines.cgu_amendments_reader import CguFormatError, iter_payment_rows
    base = fixture_text()
    for bad in (base.replace('"Emenda de Bancada"', '"Emenda Nova"'),
                base.replace('"209902";"99900001000150"', '"209913";"99900001000150"'),
                base.replace('"2000000,00"', '"2000000.00"')):
        with pytest.raises(ValueError):
            list(iter_payment_rows(make_cgu_zip(tmp_path, payments=bad)))
    assert issubclass(CguFormatError, ValueError)


def test_type_slugs_cover_the_five_cgu_types():
    from pipelines.cgu_amendments_reader import type_slug
    assert type_slug("Emenda Individual - Transferências com Finalidade Definida") == "finalidade_definida"
    assert type_slug("Emenda Individual - Transferências Especiais") == "transferencia_especial"
    assert type_slug("Emenda de Bancada") == "bancada"
    assert type_slug("Emenda de Comissão") == "comissao"
    assert type_slug("EMENDA DE RELATOR") == "relator"


def test_amendment_attributes_pick_the_most_paid_row(tmp_path):
    from pipelines.cgu_amendments_reader import AmendmentAttributes, read_amendment_attributes
    attrs = read_amendment_attributes(make_cgu_zip(tmp_path))
    assert attrs == {
        "209999910001": AmendmentAttributes("Saúde", "Assistência hospitalar e ambulatorial", "SAO PAULO (UF)", 2),
        "209999910002": AmendmentAttributes("Educação", "Ensino fundamental", "ZZTEST CITY - SP", 1),
    }


def test_reads_every_convenio_row_of_the_fixture(tmp_path):
    from pipelines.cgu_amendments_reader import iter_convenio_rows
    rows = list(iter_convenio_rows(make_cgu_zip(tmp_path)))
    assert len(rows) == 9
    first = rows[0]
    assert (first.amendment_code, first.type, first.convenente_name, first.convenio_number) == (
        "209999910002", "finalidade_definida", "ZZTEST CONSTRUTORA LTDA", "900001")
    assert (first.function, first.subfunction, first.locality, first.object_description) == (
        "Educação", "Ensino fundamental", "ZZTEST CITY - SP", "CONSTRUCAO DE ESCOLA ZZTEST")
    assert (first.published_date, first.value) == (date(2099, 3, 15), Decimal("100000.00"))
    assert sum((r.value for r in rows), Decimal("0")) == Decimal("1463000.50")
    assert len({r.line_key for r in rows}) == 8                       # one exact duplicate line


def test_convenio_placeholders_become_none(tmp_path):
    from pipelines.cgu_amendments_reader import iter_convenio_rows
    rows = list(iter_convenio_rows(make_cgu_zip(tmp_path)))
    blank = rows[2]
    assert (blank.published_date, blank.object_description) == (None, None)
    no_code = rows[7]
    assert no_code.amendment_code is None and no_code.convenio_number == "900004"
    assert rows[3].convenio_number == "9A0003"                       # kept as published, not numeric


def test_convenio_header_change_fails_loudly(tmp_path):
    from pipelines.cgu_amendments_reader import CguFormatError, iter_convenio_rows
    text = fixture_text(CONVENIOS_FIXTURE).replace('"Convenente"', '"Nome do Convenente"', 1)
    with pytest.raises(CguFormatError, match="unexpected header"):
        list(iter_convenio_rows(make_cgu_zip(tmp_path, convenios=text)))


def test_convenio_bad_values_fail_loudly(tmp_path):
    from pipelines.cgu_amendments_reader import iter_convenio_rows
    base = fixture_text(CONVENIOS_FIXTURE)
    for bad in (base.replace('"15/03/2099"', '"2099-03-15"', 1),         # not dd/mm/yyyy
                base.replace('"100000,00"', '"100000.00"', 1),           # dot decimal
                base.replace('"250000,00"', '""', 1),                    # blank value
                base.replace('"209999912501"', '"2099-9912501"', 1),     # not a 12-digit code
                base.replace('"900005"', '""', 1),                       # blank convênio number
                base.replace('"Emenda de Bancada"', '"Emenda Nova"', 1)):
        with pytest.raises(ValueError):
            list(iter_convenio_rows(make_cgu_zip(tmp_path, convenios=bad)))


def test_parse_br_date():
    from pipelines.cgu_amendments_reader import CguFormatError, parse_br_date
    assert parse_br_date("10/01/2025") == date(2025, 1, 10)
    assert parse_br_date("") is None and parse_br_date("Sem informação") is None
    for bad in ("31/02/2025", "2025-01-10", "1/1/2025"):
        with pytest.raises(CguFormatError):
            parse_br_date(bad)
