"""URL -> fixture routes for the identity loader tests (FixtureHttp, no network)."""
from tests.conftest import request_key

CAMARA = "https://dadosabertos.camara.leg.br/api/v2"
SENADO = "https://legis.senado.leg.br/dadosabertos"


def _camara_list(legislature: int, page: int) -> str:
    return request_key(f"{CAMARA}/deputados", {
        "idLegislatura": legislature, "itens": 100, "pagina": page, "ordem": "ASC", "ordenarPor": "id"})


CAMARA_ROUTES = {
    _camara_list(56, 1): "camara/deputies.json#lists.56",
    _camara_list(57, 1): "camara/deputies.json#lists.57p1",
    _camara_list(57, 2): "camara/deputies.json#lists.57p2",
    **{f"{CAMARA}/deputados/{i}": f"camara/deputies.json#details.{i}" for i in (9990001, 9990002, 9990003)},
}

SENADO_ROUTES = {
    f"{SENADO}/senador/lista/legislatura/57": "senado/senators.json#lists.57",
    **{f"{SENADO}/senador/{c}": f"senado/senators.json#{c}.detail" for c in range(9990101, 9990106)},
    **{f"{SENADO}/senador/{c}/mandatos": f"senado/senators.json#{c}.mandates" for c in range(9990101, 9990106)},
}
