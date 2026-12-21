"""Sentinel SIOP author rules and the sentinel people the CGU fixture's person codes resolve to."""
from __future__ import annotations

from datetime import date

from pipelines.siop_authors import AuthorCodeRules
from tests.conftest import make_sentinel_mandate, make_sentinel_person

# Same shape as the real ranges, shifted into the sentinel space ('999...' / '-999').
SENTINEL_AUTHOR_RULES = AuthorCodeRules(
    bancada=((999102, 999128),),
    comissao=((999501, 999599), (999600, 999699)),
    relator=frozenset({"999810", "-999"}),
    unknown=frozenset({"S/I"}),
)
WINDOW = (date(2095, 2, 1), date(2103, 1, 31))   # in force on proposal_date(2099) = 2098-11-01


def make_fixture_people(engine) -> dict[str, int]:
    """Persons behind the fixture codes 9991 (ALFA, deputy), 9992 (GAMA, senator found by tokens),
    9993 (two HOMONIMO deputies -> review), 9994 (EPSILON, deputy) and the successor ZETA."""
    people: dict[str, int] = {}
    specs = (
        ("ALFA", "ZZTEST ALFA PRIMEIRO", date(1900, 1, 1), (("camara", "9990201", 99, *WINDOW, "ZZTEST ALFA"),)),
        ("GAMA", "ZZTEST GAMA DELTA SILVA", date(1900, 1, 2), (
            ("camara", "9990202", 98, date(2091, 2, 1), date(2095, 1, 31), "ZZTEST GAMA"),
            ("senado", "9990302", 99, *WINDOW, "ZZTEST GAMA"))),
        ("HOMONIMO1", "ZZTEST HOMONIMO", date(1900, 1, 3), (("camara", "9990203", 99, *WINDOW, "ZZTEST HOMONIMO"),)),
        ("HOMONIMO2", "ZZTEST HOMONIMO", date(1900, 1, 4), (("camara", "9990204", 99, *WINDOW, "ZZTEST HOMONIMO"),)),
        ("EPSILON", "ZZTEST EPSILON", date(1900, 1, 5), (("camara", "9990205", 99, *WINDOW, "ZZTEST EPSILON"),)),
        ("ZETA", "ZZTEST ZETA", date(1900, 1, 6), (("camara", "9990206", 99, *WINDOW, "ZZTEST ZETA"),)),
    )
    for label, civil, birth, mandates in specs:
        person_id = make_sentinel_person(engine, civil, birth)
        for house, member, legislature, start, end, name in mandates:
            make_sentinel_mandate(engine, person_id, house=house, member_id=member, legislature=legislature,
                                  start_date=start, end_date=end, display_name=name)
        people[label] = person_id
    return people
