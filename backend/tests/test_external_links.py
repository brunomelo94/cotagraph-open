"""External deep-link builders (ADR-023 §5-§6): pure functions, one home, official hosts only.

These tests assert link strings and never fetch the URLs: the Portal da Transparência answers 405 to
non-browser clients and sits behind a human check."""
from urllib.parse import urlparse

import pytest

from app.queries import external_links as links


def test_portal_convenio_url_is_the_verified_pattern():
    assert links.portal_convenio_url("965689") == "https://portaldatransparencia.gov.br/convenios/965689"


def test_transferegov_convenio_url_is_the_link_the_portal_itself_offers():
    assert links.transferegov_convenio_url("965689") == (
        "https://discricionarias.transferegov.sistema.gov.br/voluntarias/ConsultarProposta/"
        "ResultadoDaConsultaDeConvenioSelecionarConvenio.do?sequencialConvenio=965689&Usr=guest&Pwd=guest"
    )


def test_portal_amendment_url_for_a_siop_code():
    assert links.portal_amendment_url("202460110004") == (
        "https://portaldatransparencia.gov.br/emendas/detalhe?codigoEmenda=202460110004"
    )


def test_portal_legal_entity_url_for_a_cnpj():
    assert links.portal_legal_entity_url("06535751000199") == (
        "https://portaldatransparencia.gov.br/pessoa-juridica/06535751000199"
    )


@pytest.mark.parametrize("number", ["99A002", "1AAQKR", "", "12 34", "../x", "12345?x=1"])
def test_convenio_links_are_omitted_for_numbers_that_are_not_sequential_ids(number):
    # 298 CGU convênio numbers are not purely numeric; the portals identify a convênio by a numeric id,
    # so a link for them would be a guess. Never build a URL from free text.
    assert links.portal_convenio_url(number) is None
    assert links.transferegov_convenio_url(number) is None


@pytest.mark.parametrize("code", ["SI-0a1b2c3d", "ZZ", "", "2024601100041", "20246011000a", "x" * 12])
def test_portal_amendment_url_is_omitted_for_synthetic_or_malformed_codes(code):
    assert links.portal_amendment_url(code) is None


@pytest.mark.parametrize("cnpj", [None, "", "123", "0653575100019A", "065357510001990"])
def test_portal_legal_entity_url_is_omitted_without_a_well_formed_cnpj(cnpj):
    assert links.portal_legal_entity_url(cnpj) is None


def test_every_builder_targets_an_allow_listed_official_host():
    urls = [
        links.portal_convenio_url("965689"),
        links.transferegov_convenio_url("965689"),
        links.portal_amendment_url("202460110004"),
        links.portal_legal_entity_url("06535751000199"),
    ]
    for url in urls:
        parsed = urlparse(url)
        assert parsed.scheme == "https" and parsed.hostname in links.ALLOWED_HOSTS
    assert links.ALLOWED_HOSTS == {"portaldatransparencia.gov.br", "discricionarias.transferegov.sistema.gov.br"}
