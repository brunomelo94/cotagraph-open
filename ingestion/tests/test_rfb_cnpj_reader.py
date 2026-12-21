"""RFB CNPJ release reader: pure parsing of the header-less, quoted, latin-1 CSV members (no database)."""
from datetime import date
from decimal import Decimal

import pytest

from pipelines import rfb_cnpj_reader as reader
from tests import rfb_fixtures as fx

ROOTS = frozenset({"99900001", "99900002", "99900003"})
CNPJS = frozenset({fx.SUPPLIER_CONSTRUTORA, fx.SUPPLIER_MEI, fx.SUPPLIER_BRANCH})


@pytest.fixture
def release(tmp_path):
    return fx.make_release_dir(tmp_path / "release", split=False)


def test_companies_keep_only_wanted_roots_and_parse_the_layout(release):
    counter = reader.RowCounter()
    rows = {r.cnpj_basico: r for r in reader.iter_companies(release / "Empresas0.zip", ROOTS, counter)}
    assert set(rows) == {"99900001", "99900002", "99900003"}
    assert counter.rows == 4                                   # every line is counted, kept or not
    c = rows["99900001"]
    assert (c.legal_name, c.legal_nature_code, c.share_capital, c.size_code) == (
        "ZZTEST CONSTRUTORA LTDA", "2062", Decimal("150000.50"), "05")
    assert rows["99900003"].share_capital == Decimal("0.00")
    assert not hasattr(c, "responsible_qualification")         # data minimisation: only what B1 stores


def test_blank_share_capital_is_none():
    line = fx.empresa("99900001", "ZZTEST X", "2062", "", "05")
    row = reader.parse_company(reader.split_line(line, reader.EMPRESAS_COLUMNS, "Empresas", 1))
    assert row.share_capital is None


def test_establishments_keep_supplier_cnpjs_and_headquarters_of_wanted_roots(release):
    rows = list(reader.iter_establishments(release / "Estabelecimentos0.zip", ROOTS, CNPJS))
    assert sorted(r.cnpj for r in rows) == sorted([
        fx.SUPPLIER_CONSTRUTORA, fx.SUPPLIER_MEI, "99900003000102", fx.SUPPLIER_BRANCH])
    # 99900001's branch (order 0002) is not a supplier CNPJ and not a headquarters: dropped.
    by_cnpj = {r.cnpj: r for r in rows}
    hq = by_cnpj[fx.SUPPLIER_CONSTRUTORA]
    assert hq.is_headquarters is True
    assert hq.status_code == "02" and hq.status_date == date(2022, 3, 15)
    assert hq.opening_date == date(2022, 3, 15)
    assert hq.cnae_main_code == "4120400" and hq.cnae_secondary_codes == ["4399103", "4211101"]
    assert hq.uf == "PI" and hq.municipality_code == "1219"
    branch = by_cnpj[fx.SUPPLIER_BRANCH]
    assert branch.is_headquarters is False and branch.status_date is None   # '0' = no date
    assert by_cnpj["99900003000102"].is_headquarters is True


def test_iter_establishments_identifies_headquarters_by_matriz_flag_not_order_0001(tmp_path):
    rows = [
        fx.estabelecimento("99900010", "0001", "00", "2", "08", "20200101", "20150101", "4711301"),
        fx.estabelecimento("99900010", "0002", "81", "2", "02", "20240101", "20240101", "4711302"),
        fx.estabelecimento("99900010", "0003", "62", "1", "02", "20120304", "20120304", "4711301"),
    ]
    path = _zip_with(tmp_path, "Estabelecimentos0.zip", "K.ESTABELE", "\n".join(rows) + "\n")
    found = list(reader.iter_establishments(path, frozenset({"99900010"}), frozenset({"99900010000281"})))
    by_cnpj = {r.cnpj: r for r in found}
    assert set(by_cnpj) == {"99900010000281", "99900010000362"}
    assert by_cnpj["99900010000281"].is_headquarters is False
    assert by_cnpj["99900010000362"].is_headquarters is True


def test_partners_map_kinds_and_expose_no_representative_or_age_bracket(release):
    rows = list(reader.iter_partners(release / "Socios0.zip", ROOTS))
    assert [(r.cnpj_basico, r.kind, r.name) for r in rows] == [
        ("99900001", "natural_person", "ZZTEST SOCIO UM"),
        ("99900001", "legal_entity", "ZZTEST HOLDING SA"),
        ("99900003", "natural_person", "ZZTEST SOCIO TRES"),
        ("99900003", "foreign", "ZZTEST FOREIGN PARTNER"),
    ]
    first = rows[0]
    assert first.document == "***111222**" and first.qualification_code == "49" and first.entry_date == date(2022, 3, 15)
    assert rows[2].entry_date is None
    stored = set(vars(first)) - {"line_key"}
    assert stored == {"cnpj_basico", "kind", "name", "document", "qualification_code", "entry_date"}


def test_unknown_partner_kind_fails_loudly():
    line = fx.socio("99900001", "7", "ZZTEST X", "***111222**")
    with pytest.raises(reader.RfbFormatError, match="identificador"):
        reader.parse_partner(reader.split_line(line, reader.SOCIOS_COLUMNS, "Socios", 1))


@pytest.mark.parametrize("line,columns", [
    ('"99900001";"ZZTEST X";"2062";"49";"1,00";"05"', reader.EMPRESAS_COLUMNS),          # one column short
    ('99900001;ZZTEST X;2062;49;1,00;05;', reader.EMPRESAS_COLUMNS),                      # unquoted layout
])
def test_layout_changes_raise(line, columns):
    with pytest.raises(reader.RfbFormatError, match="layout"):
        reader.split_line(line, columns, "Empresas", 1)


def test_a_zip_whose_first_line_breaks_the_layout_fails_even_when_nothing_matches(tmp_path):
    path = fx.write_member_zip(tmp_path / "Empresas0.zip", "EMPRECSV", ['"99900001";"ZZTEST X";"2062"'])
    with pytest.raises(reader.RfbFormatError, match="layout"):
        list(reader.iter_companies(path, frozenset({"11111111"})))


def test_lookup_reads_codes_and_decodes_latin1(release):
    cnae = reader.read_lookup(release / "Cnaes.zip")
    assert cnae["4120400"] == "Construção de edifícios"
    assert reader.read_lookup(release / "Qualificacoes.zip")["49"] == "Sócio-Administrador"


def test_lookup_rejects_a_wrong_column_count(tmp_path):
    path = fx.write_member_zip(tmp_path / "Cnaes.zip", "CNAECSV", ['"4120400";"X";"Y"'])
    with pytest.raises(reader.RfbFormatError, match="layout"):
        reader.read_lookup(path)


@pytest.mark.parametrize("raw,expected", [
    ("19931123", date(1993, 11, 23)), ("", None), ("0", None), ("00000000", None), ("20250230", None),
    ("18000101", None), ("abcd", None), (" 20220315 ", date(2022, 3, 15)),
])
def test_parse_rfb_date(raw, expected):
    assert reader.parse_rfb_date(raw) == expected


@pytest.mark.parametrize("raw,expected", [("2000,00", Decimal("2000.00")), ("1,5", Decimal("1.50")), ("", None),
                                          ("1000000000000,00", Decimal("1000000000000.00"))])
def test_parse_capital(raw, expected):
    assert reader.parse_capital(raw) == expected


def test_unparseable_capital_is_a_format_error():
    with pytest.raises(reader.RfbFormatError, match="capital"):
        reader.parse_capital("12.5.1")


@pytest.mark.parametrize("kind,raw,expected,rejected", [
    ("natural_person", "***123456**", "***123456**", False),
    ("natural_person", "12345678901", None, True),            # a full CPF is never stored
    ("natural_person", "123.456.789-01", None, True),
    ("natural_person", "", None, False),
    ("foreign", "***000000**", "***000000**", False),
    ("legal_entity", "99900099", "99900099", False),
    ("legal_entity", "99900099000100", "99900099000100", False),
    ("legal_entity", "9990009", None, True),
])
def test_sanitize_partner_document(kind, raw, expected, rejected):
    assert reader.sanitize_partner_document(kind, raw) == (expected, rejected)


def test_label_maps_cover_the_layout_enumerations():
    assert reader.REGISTRATION_STATUS["02"] == "Ativa" and reader.REGISTRATION_STATUS["08"] == "Baixada"
    assert reader.COMPANY_SIZE["01"] == "Microempresa" and reader.COMPANY_SIZE["05"] == "Demais"


# --- quoted fields with embedded line breaks (the real release has them in addresses) ---------------------------

def _zip_with(tmp_path, name, member, text):
    path = tmp_path / name
    import zipfile
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(member, text.encode("latin-1"))
    return path


def test_an_establishment_whose_address_breaks_over_lines_is_one_record(tmp_path):
    broken = fx.estabelecimento("99900001", "0001", "01", "1", "02", "20220315", "20220315", "4120400", "4399103,4211101",
                                bairro="PARQUE\nRESIDENCIAL DA LAPA", complemento="APTO 1\nBLOCO B")
    following = fx.estabelecimento("99900002", "0001", "55", "1", "08", "20240601", "20190610", "4711302", uf="SP", municipio="7107")
    assert broken.count("\n") == 2
    path = _zip_with(tmp_path, "Estabelecimentos0.zip", "K.ESTABELE", broken + "\n" + following + "\n")
    counter = reader.RowCounter()
    rows = list(reader.iter_establishments(path, ROOTS, CNPJS, counter))
    assert [r.cnpj for r in rows] == [fx.SUPPLIER_CONSTRUTORA, fx.SUPPLIER_MEI]
    assert rows[0].cnae_secondary_codes == ["4399103", "4211101"] and rows[0].uf == "PI"
    assert counter.rows == 2                       # records, not physical lines


def test_the_real_failure_shape_a_continuation_line_that_starts_with_a_closing_quote(tmp_path):
    """Line 15315205 of the live file: the address field is cut by a break, so the next physical line starts `";"PARQUE...`."""
    broken = fx.estabelecimento("99900001", "0001", "01", "1", "02", "20220315", "20220315", "4120400",
                                complemento="LOTE 7\n", bairro="PARQUE RESIDENCIAL DA LAPA")
    assert '\n";"PARQUE RESIDENCIAL DA LAPA"' in broken
    path = _zip_with(tmp_path, "Estabelecimentos0.zip", "K.ESTABELE", broken + "\n")
    [row] = list(reader.iter_establishments(path, ROOTS, CNPJS))
    assert row.cnpj == fx.SUPPLIER_CONSTRUTORA and row.uf == "PI"


def test_doubled_quotes_and_crlf_inside_quoted_fields(tmp_path):
    name = 'ZZTEST "EXTRA" COMERCIO\r\nDE ALIMENTOS'
    lines = [fx.empresa("99900001", name, "2062", "1,00", "05"), fx.empresa("99900003", 'ZZTEST "Q" LTDA', "2046", "2,00", "03")]
    assert '""EXTRA""' in lines[0] and '""Q""' in lines[1]
    text = "\r\n".join(lines) + "\r\n"
    path = _zip_with(tmp_path, "Empresas0.zip", "K.EMPRECSV", text)
    counter = reader.RowCounter()
    rows = {r.cnpj_basico: r for r in reader.iter_companies(path, ROOTS, counter)}
    assert rows["99900001"].legal_name == 'ZZTEST "EXTRA" COMERCIO\r\nDE ALIMENTOS'
    assert rows["99900003"].legal_name == 'ZZTEST "Q" LTDA'
    assert counter.rows == 2


def test_a_partner_name_with_a_line_break_and_doubled_quotes_is_one_record(tmp_path):
    first = fx.socio("99900001", "2", 'ZZTEST "A"\nSOCIO', "***111222**")
    second = fx.socio("99900003", "1", "ZZTEST HOLDING SA", "99900099")
    path = _zip_with(tmp_path, "Socios0.zip", "K.SOCIOCSV", first + "\n" + second + "\n")
    counter = reader.RowCounter()
    rows = list(reader.iter_partners(path, ROOTS, counter))
    assert [(r.cnpj_basico, r.name) for r in rows] == [("99900001", 'ZZTEST "A"\nSOCIO'), ("99900003", "ZZTEST HOLDING SA")]
    assert counter.rows == 2


def test_a_lookup_description_with_a_line_break_is_one_record(tmp_path):
    path = _zip_with(tmp_path, "Cnaes.zip", "CNAECSV", '"4120400";"Construção\nde edifícios"\n"4399103";"Obras"\n')
    assert reader.read_lookup(path) == {"4120400": "Construção\nde edifícios", "4399103": "Obras"}


def test_skipped_records_with_line_breaks_are_still_counted_and_not_parsed(tmp_path):
    other = fx.estabelecimento("99900009", "0001", "00", "1", "02", "20200101", "20200101", "4711301", bairro="OUTRO\nBAIRRO")
    path = _zip_with(tmp_path, "Estabelecimentos0.zip", "K.ESTABELE", other + "\n")
    counter = reader.RowCounter()
    assert list(reader.iter_establishments(path, ROOTS, CNPJS, counter)) == []
    assert counter.rows == 1


def test_a_record_that_still_lacks_a_quoted_root_after_joining_is_a_layout_change(tmp_path):
    good = fx.empresa("99900001", "ZZTEST X", "2062", "1,00", "05")
    path = _zip_with(tmp_path, "Empresas0.zip", "K.EMPRECSV", good + "\n" + 'garbage without quotes\n')
    with pytest.raises(reader.RfbFormatError, match="no quoted cnpj_basico"):
        list(reader.iter_companies(path, ROOTS))


def test_an_unterminated_quote_at_end_of_file_is_a_layout_error_naming_the_start_line(tmp_path):
    good = fx.empresa("99900001", "ZZTEST X", "2062", "1,00", "05")
    path = _zip_with(tmp_path, "Empresas0.zip", "K.EMPRECSV", good + "\n" + '"99900002";"ZZTEST OPEN\n')
    with pytest.raises(reader.RfbFormatError, match=r"line 2.*unterminated"):
        list(reader.iter_companies(path, ROOTS))


def test_a_runaway_quote_is_cut_off_instead_of_swallowing_the_file(tmp_path):
    runaway = '"99900002";"ZZTEST OPEN\n' + "\n".join(["x"] * (reader.MAX_RECORD_LINES + 5)) + "\n"
    path = _zip_with(tmp_path, "Empresas0.zip", "K.EMPRECSV", runaway)
    with pytest.raises(reader.RfbFormatError, match="unterminated"):
        list(reader.iter_companies(path, ROOTS))


def test_a_wrong_column_count_in_a_joined_record_is_still_rejected(tmp_path):
    bad = '"99900001";"ZZTEST\nX";"2062"\n'
    path = _zip_with(tmp_path, "Empresas0.zip", "K.EMPRECSV", bad)
    with pytest.raises(reader.RfbFormatError, match="columns"):
        list(reader.iter_companies(path, ROOTS))


def test_a_stray_quote_in_a_skipped_record_cannot_silently_swallow_the_supplier_records_after_it(tmp_path):
    stray = '"99900009";"0001";"00";"1";"";"02";"20200101";"00";"";"";"20200101";"4711301";"";"RUA";"RUA "A";"10"'
    supplier = fx.estabelecimento("99900001", "0001", "01", "1", "02", "20220315", "20220315", "4120400")
    closing = '"99900009";"0002";"00";"2";"";"02";"20200101";"00";"";"";"20200101";"4711301";"";"RUA";"B"C";"10"'
    path = _zip_with(tmp_path, "Estabelecimentos0.zip", "K.ESTABELE",
                     fx.estabelecimento("99900009", "0003", "00", "1", "02", "20200101", "20200101", "4711301") + "\n"
                     + "\n".join([stray, supplier, closing]) + "\n")
    with pytest.raises(reader.RfbFormatError, match="line 2: layout changed"):
        list(reader.iter_establishments(path, ROOTS, CNPJS))


def test_iter_companies_by_name_matches_accent_case_token_and_multiline(tmp_path):
    rows = [
        fx.empresa("99900010", "ZZTEST PRODUÇÕES E EVENTOS LTDA", "2062", "100,00", "05"),
        fx.empresa("99900011", 'ZZTEST OUTRA "EMPRESA"\nLTDA', "2062", "10,00", "05"),
        fx.empresa("99900012", "ZZTEST ALFA BETA GAMA SA", "2046", "50,00", "05"),
        fx.empresa("99900013", "ZZTEST SEM RELACAO LTDA", "2062", "1,00", "01"),
    ]
    path = _zip_with(tmp_path, "Empresas0.zip", "K.EMPRECSV", "\n".join(rows) + "\n")
    counter = reader.RowCounter()
    found = list(reader.iter_companies_by_name(
        path, ["zztest producoes", "ZZTEST OUTRA EMPRESA", "ZZTEST ALFA GAMA"], counter))
    assert [r.cnpj_basico for r in found] == ["99900010", "99900011", "99900012"]
    assert counter.rows == 4


def test_iter_establishments_for_roots_keeps_headquarters_and_branches(release):
    rows = list(reader.iter_establishments_for_roots(release / "Estabelecimentos0.zip", frozenset({"99900003"})))
    assert sorted(r.cnpj for r in rows) == ["99900003000102", fx.SUPPLIER_BRANCH]
