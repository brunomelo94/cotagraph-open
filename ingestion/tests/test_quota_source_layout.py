"""Quota source layouts (PR A1, quota history 2020-2021) and the alphanumeric-CNPJ counter (risk R6).

The Câmara CEAP and Senado CEAPS loaders read their sources by column / key name and silently
get None for a name that disappears upstream. The frozen lists below are the layouts the real
2020 and 2021 files carried when they were verified (2026-11-11: Câmara `Ano-2020.csv` 167,144
rows and `Ano-2021.csv` 218,761 rows, both with exactly this 32-column header; Senado
`despesas_ceaps/2020` 14,088 records and `/2021` 16,827, both with exactly these 13 keys), so a
layout change that would break a backfill or a re-run of those years is caught here. Pure parsing
tests: no network, no database.
"""
import csv
import io
import json

from tests.conftest import FIXTURES

CAMARA_HEADER_2020 = [
    "txNomeParlamentar", "cpf", "ideCadastro", "nuCarteiraParlamentar", "nuLegislatura", "sgUF",
    "sgPartido", "codLegislatura", "numSubCota", "txtDescricao", "numEspecificacaoSubCota",
    "txtDescricaoEspecificacao", "txtFornecedor", "txtCNPJCPF", "txtNumero", "indTipoDocumento",
    "datEmissao", "vlrDocumento", "vlrGlosa", "vlrLiquido", "numMes", "numAno", "numParcela",
    "txtPassageiro", "txtTrecho", "numLote", "numRessarcimento", "datPagamentoRestituicao",
    "vlrRestituicao", "nuDeputadoId", "ideDocumento", "urlDocumento",
]
CAMARA_COLUMNS_READ = {
    "ideCadastro", "codLegislatura", "nuLegislatura", "numAno", "numMes", "datEmissao", "txtCNPJCPF",
    "txtFornecedor", "txtDescricao", "txtDescricaoEspecificacao", "txtNumero", "indTipoDocumento",
    "numParcela", "ideDocumento", "vlrDocumento", "vlrGlosa", "vlrLiquido", "vlrRestituicao",
    "txNomeParlamentar",
}
SENADO_KEYS_2020 = {
    "ano", "mes", "data", "codSenador", "nomeSenador", "cpfCnpj", "fornecedor", "tipoDespesa",
    "documento", "tipoDocumento", "detalhamento", "valorReembolsado", "id",
}
SENADO_KEYS_READ = SENADO_KEYS_2020 - {"detalhamento"}  # read only to be redacted, never stored

ALPHANUMERIC_CNPJ = "12.ABC.345/01DE-35"  # 12 alphanumeric characters + 2 numeric check digits


def _camara_csv(**overrides) -> str:
    row = dict.fromkeys(CAMARA_HEADER_2020, "")
    row.update(
        txNomeParlamentar="ZZTEST ALFA", ideCadastro="9990001", nuLegislatura="2019", codLegislatura="56",
        txtDescricao="MANUTENÇÃO DE ESCRITÓRIO DE APOIO À ATIVIDADE PARLAMENTAR",
        txtFornecedor="ZZTEST PAPELARIA", txtCNPJCPF="99.900.001/0001-50", txtNumero="NF-1",
        datEmissao="2020-03-10T00:00:00", vlrDocumento="100.00", vlrGlosa="0", vlrLiquido="100.00",
        numMes="3", numAno="2020", numParcela="0", ideDocumento="7000001")
    row.update(overrides)
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";", lineterminator="\n")
    writer.writerow(CAMARA_HEADER_2020)
    writer.writerow([row[c] for c in CAMARA_HEADER_2020])
    return out.getvalue()


def _parse_camara(text: str):
    from pipelines.ceap_v2_loader import parse_ceap_rows
    return parse_ceap_rows(csv.DictReader(io.StringIO(text), delimiter=";"), "TEST-Ano-2020.csv.zip")


def test_committed_camara_fixture_has_the_real_2020_layout():
    header = (FIXTURES / "ceap" / "Ano-2099.csv").read_text(encoding="utf-8-sig").splitlines()[0].split(";")
    assert header == CAMARA_HEADER_2020


def test_camara_loader_reads_only_columns_the_2020_layout_has():
    assert CAMARA_COLUMNS_READ <= set(CAMARA_HEADER_2020)


def test_camara_loader_parses_a_2020_shaped_file():
    staged = _parse_camara(_camara_csv())
    assert (staged.source_rows, len(staged.rows), str(staged.source_sum)) == (1, 1, "100.00")
    row = staged.rows[0]
    assert (row["year"], row["month"], row["_legislature"], row["_member"]) == (2020, 3, 56, "9990001")
    assert row["document_number"] == "NF-1" and row["source_document_id"] == "7000001"
    assert staged.stats["supplier_company"] == 1


def test_camara_2020_refund_and_zero_document_id_lines_are_kept():
    # the documented 2020/2021 quirks (data_quality.md A12): ideDocumento = 0 and signed refunds
    staged = _parse_camara(_camara_csv(ideDocumento="0", vlrDocumento="-50.00", vlrLiquido="-50.00"))
    assert staged.stats["negative_rows"] == 1
    assert staged.rows[0]["source_document_id"] == "0" and str(staged.rows[0]["net_brl"]) == "-50.00"


def test_committed_senado_fixture_has_the_real_2020_keys():
    records = json.loads((FIXTURES / "ceaps" / "despesas_2099.json").read_text(encoding="utf-8"))
    assert set().union(*(r.keys() for r in records)) <= SENADO_KEYS_2020
    assert SENADO_KEYS_READ <= SENADO_KEYS_2020


def test_senado_loader_parses_a_2020_shaped_record():
    from pipelines.ceaps_loader import parse_ceaps_records
    record = {
        "id": 99900001, "ano": 2020, "mes": 3, "data": "2020-03-10", "codSenador": 9990101,
        "nomeSenador": "ZZTEST ALFA", "cpfCnpj": "99.900.001/0001-50", "fornecedor": "ZZTEST PAPELARIA",
        "tipoDespesa": "Aluguel de imóveis", "documento": "NF-1", "tipoDocumento": "Nota Fiscal",
        "detalhamento": "", "valorReembolsado": 100.0,
    }
    assert set(record) == SENADO_KEYS_2020
    staged = parse_ceaps_records([record], "TEST-despesas_ceaps/2020")
    assert (staged.source_rows, str(staged.source_sum)) == (1, "100.00")
    row = staged.rows[0]
    assert (row["year"], row["month"], row["_member"], row["source_document_id"]) == (2020, 3, "9990101", "99900001")


def test_is_alphanumeric_cnpj_separates_letters_from_numeric_cnpjs():
    from pipelines.supplier_dim import is_alphanumeric_cnpj
    assert is_alphanumeric_cnpj(ALPHANUMERIC_CNPJ)
    assert is_alphanumeric_cnpj("12ABC34501DE35")
    assert not is_alphanumeric_cnpj("99.900.001/0001-50")      # numeric CNPJ
    assert not is_alphanumeric_cnpj("999.000.000-11")           # CPF
    assert not is_alphanumeric_cnpj("TKT-1")                    # free text in the document field
    assert not is_alphanumeric_cnpj("")
    assert not is_alphanumeric_cnpj(None)


def test_camara_loader_counts_alphanumeric_cnpj_rows():
    staged = _parse_camara(_camara_csv(txtCNPJCPF=ALPHANUMERIC_CNPJ))
    assert staged.stats["alphanumeric_cnpj_rows"] == 1
    assert "alphanumeric_cnpj_rows" not in _parse_camara(_camara_csv()).stats


def test_senado_loader_counts_alphanumeric_cnpj_rows():
    from pipelines.ceaps_loader import parse_ceaps_records
    record = {"id": 99900002, "ano": 2020, "mes": 3, "data": "2020-03-10", "codSenador": 9990101,
              "cpfCnpj": ALPHANUMERIC_CNPJ, "fornecedor": "ZZTEST NOVA LTDA", "tipoDespesa": "Aluguel de imóveis",
              "documento": "NF-2", "tipoDocumento": "Nota Fiscal", "valorReembolsado": 10.0}
    assert parse_ceaps_records([record], "TEST-despesas_ceaps/2020").stats["alphanumeric_cnpj_rows"] == 1
    assert "alphanumeric_cnpj_rows" not in parse_ceaps_records([{**record, "cpfCnpj": "99.900.001/0001-50"}],
                                                               "TEST-despesas_ceaps/2020").stats
