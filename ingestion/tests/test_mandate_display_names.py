"""Mandates keep the parliamentary name used in that house/legislature (ADR-021): SIOP author names
match it (e.g. 'WEVERTON' as senator vs 'Weverton Rocha' as deputy)."""
import json
from datetime import date

from sqlalchemy import text

from tests.conftest import FIXTURES


def test_camara_mandates_take_the_legislature_list_name():
    from pipelines.camara_identity_loader import build_people, redact_deputy_detail
    raw = json.loads((FIXTURES / "camara" / "deputies.json").read_text(encoding="utf-8"))
    members = {56: raw["lists"]["56"]["dados"], 57: raw["lists"]["57p1"]["dados"] + raw["lists"]["57p2"]["dados"]}
    details = {int(k): redact_deputy_detail({"dados": v["dados"]})["dados"] for k, v in raw["details"].items()}
    alfa = {p.source_id: p for p in build_people(members, details)}["9990001"]
    assert [(m.legislature, m.display_name) for m in alfa.mandates] == [(56, "ZZTEST ALFA"), (57, "ZZTEST ALFA")]


def test_senado_mandates_take_the_parliamentary_name():
    from pipelines.senado_identity_loader import build_person
    raw = json.loads((FIXTURES / "senado" / "senators.json").read_text(encoding="utf-8"))["9990101"]
    person = build_person("9990101", raw["detail"]["DetalheParlamentar"]["Parlamentar"],
                          [raw["mandates"]["MandatoParlamentar"]["Parlamentar"]["Mandatos"]["Mandato"]])
    assert [m.display_name for m in person.mandates] == ["Zztest Alfa"]


def test_mandate_display_name_is_persisted_and_updated(v2_engine):
    from pipelines.identity_resolution import MandateIn, SourcePerson, write_identity

    def person(name):
        return SourcePerson("camara", "9990901", "ZZTEST NOME", "ZZTEST NOME", date(1900, 1, 9), None, (
            MandateIn("camara", "9990901", 57, date(2023, 2, 1), date(2027, 1, 31), "PXA", "AC", display_name=name),))

    assert write_identity(v2_engine, "camara_identity", "TEST-names", [person("ZZTEST NOME")]).ok
    assert write_identity(v2_engine, "camara_identity", "TEST-names", [person("ZZTEST NOVO NOME")]).ok
    with v2_engine.connect() as conn:
        assert conn.execute(text("SELECT display_name FROM mandate WHERE house_member_id = '9990901'")
                            ).scalar_one() == "ZZTEST NOVO NOME"
