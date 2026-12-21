"""Builds Receita Federal CNPJ-release-shaped ZIPs for the RFB loader tests.

Every CNPJ here is a sentinel (root `999xxxxx`), every name starts with ZZTEST, and every CPF is
fabricated. Like the real release the members are header-less, `;`-separated, every field quoted and
encoded in latin-1; each ZIP holds one member named like the RFB's (`K3241.K03200Y0.D61010.EMPRECSV`).
"""
from __future__ import annotations

import zipfile
from pathlib import Path

SNAPSHOT = "TEST-2099-01"          # 'TEST-' marks sentinel rows (tests/conftest.py)

# Supplier CNPJs the tests insert (root + order + check digits; checksums are not validated by the loader).
SUPPLIER_CONSTRUTORA = "99900001000101"    # headquarters of 99900001, paid by sentinel amendments
SUPPLIER_MEI = "99900002000155"            # MEI whose razao_social embeds the owner's CPF
SUPPLIER_BRANCH = "99900003000283"         # a BRANCH (order 0002) of 99900003; its headquarters is not a supplier
NOT_A_SUPPLIER = "99900009000100"          # in the release, absent from Cotagraph


def quoted(values) -> str:
    """One record: every field quoted, an embedded quote doubled (CSV style); embedded line breaks stay as they are."""
    return ";".join('"' + str(v).replace('"', '""') + '"' for v in values)


def empresa(basico, name, natureza, capital, porte, qualificacao="49", ente=""):
    return quoted([basico, name, natureza, qualificacao, capital, porte, ente])


def estabelecimento(basico, ordem, dv, matriz, situacao, data_situacao, inicio, cnae, secundaria="", uf="PI",
                    municipio="1219", motivo="00", fantasia="", logradouro="DAS FLORES", complemento="", bairro="CENTRO"):
    return quoted([basico, ordem, dv, matriz, fantasia, situacao, data_situacao, motivo, "", "", inicio, cnae,
                   secundaria, "RUA", logradouro, "10", complemento, bairro, "64000000", uf, municipio,
                   "86", "99999999", "", "", "", "", "contato@example.invalid", "", ""])


def socio(basico, kind, name, document, qualificacao="49", entrada="20220315", representante="***000000**",
          nome_representante="", qual_representante="00", faixa="4"):
    return quoted([basico, kind, name, document, qualificacao, entrada, "", representante, nome_representante,
                   qual_representante, faixa])


EMPRESAS = [
    empresa("99900001", "ZZTEST CONSTRUTORA LTDA", "2062", "150000,50", "05"),
    empresa("99900002", "ZZTEST JOSE DA SILVA 12345678901", "2135", "5000,00", "01"),
    empresa("99900003", "ZZTEST COMERCIO SA", "2046", "0,00", "03"),
    empresa("99900009", 'ZZTEST OUTRA "EMPRESA"\nLTDA', "2062", "10,00", "05"),     # not a supplier: skipped as one record
]
ESTABELECIMENTOS = [
    # like the real release, an address field may break over lines (here two fields) and hold doubled quotes
    estabelecimento("99900001", "0001", "01", "1", "02", "20220315", "20220315", "4120400",
                    "4399103,4211101", uf="PI", municipio="1219", logradouro='DAS FLORES "VELHAS"',
                    complemento="SALA 1\nANDAR 2", bairro="PARQUE RESIDENCIAL\nDA LAPA"),
    estabelecimento("99900001", "0002", "82", "2", "02", "20230101", "20230101", "4120400", uf="PI"),
    estabelecimento("99900002", "0001", "55", "1", "08", "20240601", "20190610", "4711302", uf="SP",
                    municipio="7107", motivo="01"),
    estabelecimento("99900003", "0001", "02", "1", "02", "20100101", "20100101", "4711301", "", uf="MG",
                    municipio="4123"),
    estabelecimento("99900003", "0002", "83", "2", "03", "0", "20240201", "4711301", uf="RJ", municipio="6001"),
    estabelecimento("99900009", "0001", "00", "1", "02", "20200101", "20200101", "4711301"),
]
SOCIOS = [
    socio("99900001", "2", "ZZTEST SOCIO UM", "***111222**", "49", "20220315", "***999888**", "ZZTEST REPRESENTANTE"),
    socio("99900001", "1", "ZZTEST HOLDING SA", "99900099", "22", "20230101"),
    socio("99900003", "2", "ZZTEST SOCIO TRES", "***333444**", "22", "0"),
    socio("99900003", "3", "ZZTEST FOREIGN PARTNER", "***000000**", "37", "20211201"),
    socio("99900009", "2", 'ZZTEST SOCIO "OUTRO"\nDOIS', "***555666**"),
]
CNAES = [("4120400", "Construção de edifícios"), ("4399103", "Obras de alvenaria"), ("4211101", "Construção de rodovias e ferrovias"),
         ("4711302", "Comércio varejista de mercadorias em geral"), ("4711301", "Hipermercados")]
NATUREZAS = [("2062", "Sociedade Empresária Limitada"), ("2135", "Empresário (Individual)"), ("2046", "Sociedade Anônima Aberta")]
QUALIFICACOES = [("49", "Sócio-Administrador"), ("22", "Sócio"), ("37", "Sócio Pessoa Física ou Jurídica Domiciliado no Exterior")]
MOTIVOS = [("00", "SEM MOTIVO"), ("01", "EXTINCAO POR ENCERRAMENTO LIQUIDACAO VOLUNTARIA")]
MUNICIPIOS = [("1219", "TERESINA"), ("7107", "SAO PAULO"), ("4123", "BELO HORIZONTE"), ("6001", "RIO DE JANEIRO")]


def write_member_zip(path: Path, member: str, lines) -> Path:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(member, ("\n".join(lines) + "\n").encode("latin-1"))
    return path


def make_release_dir(directory: Path, *, empresas=EMPRESAS, estabelecimentos=ESTABELECIMENTOS, socios=SOCIOS,
                     split: bool = True) -> Path:
    """A directory with the release's files. split=True spreads each table over two ZIPs (0 and 1) like the real
    release's ten parts; the lookups are one ZIP each."""
    directory.mkdir(parents=True, exist_ok=True)
    for prefix, member, rows in (("Empresas", "EMPRECSV", empresas), ("Estabelecimentos", "ESTABELE", estabelecimentos),
                                 ("Socios", "SOCIOCSV", socios)):
        parts = [rows[0::2], rows[1::2]] if split else [rows, []]
        for number, part in enumerate(parts):
            write_member_zip(directory / f"{prefix}{number}.zip", f"K3241.K03200Y{number}.D61010.{member}", part)
    for name, member, rows in (("Cnaes", "CNAECSV", CNAES), ("Naturezas", "NATJUCSV", NATUREZAS),
                               ("Qualificacoes", "QUALSCSV", QUALIFICACOES), ("Motivos", "MOTICSV", MOTIVOS),
                               ("Municipios", "MUNICCSV", MUNICIPIOS)):
        write_member_zip(directory / f"{name}.zip", f"F.K03200$Z.D61010.{member}", [quoted(r) for r in rows])
    return directory
