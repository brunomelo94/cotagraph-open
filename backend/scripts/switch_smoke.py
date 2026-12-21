"""Smoke checks after a deploy, a restore or the legacy retirement (runbooks in
docs/infrastructure/local_dev.md: "Switch-over runbook (P3-6)", "Legacy retirement runbook (P3-7)").

Run inside the backend container:
    docker compose exec -T backend python - < backend/scripts/switch_smoke.py

Prints one line per check and exits 1 if any check fails. Startup waits for the databases for at most
STARTUP_WAIT_SECONDS (60 here unless set; the backend itself waits without a deadline), then exits 1.
  * current URLs: /health, deputy detail (+ amendments), company by CNPJ, graph top spenders and
    expansion, search, stats;
  * the data profile: /meta/data-profile, the newest loaded amendment year and all loaded amendment
    types visible in the API, and the senator correctness smoke -- a senator who never sat in the
    Câmara shows role "senator", the UF of the current Senado mandate, and amendment and quota totals
    equal to an independent recount from the fact tables (not from the person_totals view).
"""
import asyncio
import os
import sys
from decimal import Decimal

os.environ.setdefault("STARTUP_WAIT_SECONDS", "60")

from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.dependencies import async_session, lifespan_connections  # noqa: E402
from app.main import app  # noqa: E402

FAILED: list[str] = []


def check(ok: bool, label: str, detail: str = "") -> None:
    print(f"{'ok  ' if ok else 'FAIL'} {label}{(' -- ' + detail) if detail else ''}")
    if not ok:
        FAILED.append(label)


async def get(client, path, **params):
    response = await client.get(path, params=params)
    return response.status_code, (response.json() if response.headers.get("content-type", "").startswith("application/json") else None)


async def sql(query, **params):
    async with async_session() as session:
        return (await session.execute(text(query), params)).all()


async def current_urls(client):
    status, body = await get(client, "/health")
    check(status == 200 and body.get("pg") and body.get("neo4j"), "health reports both databases", str(body))
    status, stats = await get(client, "/api/v1/stats/summary")
    check(status == 200, "stats summary", f"HTTP {status}")

    status, top = await get(client, "/api/v1/graph/top-spenders", limit=3)
    check(status == 200, "graph top spenders", f"HTTP {status}")

    rows = await sql("SELECT pi.source_id FROM person_identity pi JOIN person_totals t ON t.person_id = pi.person_id "
                     "WHERE pi.source = 'camara' ORDER BY t.total_brl DESC LIMIT 1")
    deputy_id = int(rows[0][0])
    rows = await sql("SELECT cnpj FROM supplier_totals WHERE cnpj IS NOT NULL AND graph_eligible "
                     "ORDER BY total_brl DESC LIMIT 1")
    cnpj = rows[0][0]

    status, dep = await get(client, f"/api/v1/deputies/{deputy_id}")
    check(status == 200, f"deputy detail /deputies/{deputy_id}", f"HTTP {status}")
    status, _ = await get(client, f"/api/v1/deputies/{deputy_id}/amendments", limit=1)
    check(status == 200, f"deputy amendments /deputies/{deputy_id}/amendments", f"HTTP {status}")
    status, company = await get(client, f"/api/v1/companies/{cnpj}")
    check(status == 200, f"company by CNPJ /companies/{cnpj}", f"HTTP {status}")
    status, graph = await get(client, f"/api/v1/graph/expand/deputy_{deputy_id}", limit=20)
    if status == 404:
        # the deputy is outside the deployed graph window / profile: a person page, not a graph node
        print(f"     deputy_{deputy_id} is not in the active graph profile; expanding the top spender instead")
        status, graph = await get(client, f"/api/v1/graph/expand/{top['items'][0]['graph_id']}", limit=20)
    check(status == 200 and bool(graph.get("nodes")), "graph expansion /graph/expand/{id}", f"HTTP {status}")
    status, found = await get(client, "/api/v1/search", q="silva", limit=3)
    check(status == 200, "search", f"HTTP {status}")


async def data_profile(client):
    status, profile = await get(client, "/api/v1/meta/data-profile")
    check(status == 200, "data profile", f"HTTP {status}")
    if status != 200:
        return
    print(f"     graph profile: {profile.get('graph_profile')}, amendment years {profile.get('amendment_years')}, "
          f"types {profile.get('amendment_types')}")

    years = profile["amendment_years"]
    loaded_types = [r[0] for r in await sql(
        "SELECT DISTINCT a.type FROM amendment a JOIN amendment_payment ap ON ap.amendment_id = a.id ORDER BY 1")]
    check(sorted(profile["amendment_types"]) == sorted(loaded_types) and bool(loaded_types),
          "every loaded amendment type is in the data profile", f"{loaded_types}")
    newest = max(years)
    rows = await sql("SELECT max(extract(year FROM payment_month))::int FROM amendment_payment")
    check(newest == rows[0][0], "newest loaded amendment year is exposed", f"{newest}")

    # a person with amendments in the newest year: the by-year summary lists it (2025-2026 visible)
    rows = await sql("SELECT au.person_id FROM amendment_payment ap JOIN amendment a ON a.id = ap.amendment_id "
                     "JOIN author au ON au.id = a.author_id WHERE extract(year FROM ap.payment_month) = :y AND au.person_id IS NOT NULL "
                     "GROUP BY au.person_id ORDER BY sum(ap.value_brl) DESC LIMIT 1", y=newest)
    status, amendments = await get(client, f"/api/v1/people/{rows[0][0]}/amendments", year=newest, limit=1)
    check(status == 200 and amendments["total"] > 0, f"amendments of {newest} are served", f"HTTP {status}")

    await senator_smoke(client)


async def senator_smoke(client):
    rows = await sql("""
        SELECT m.person_id, p.civil_name_norm, m.uf
        FROM person_current_mandate m JOIN person p ON p.id = m.person_id
        WHERE m.house = 'senado'
          AND NOT EXISTS (SELECT 1 FROM mandate c WHERE c.person_id = m.person_id AND c.house = 'camara')
          AND (SELECT count(*) FROM quota_expense q JOIN mandate mm ON mm.id = q.mandate_id
               WHERE mm.person_id = m.person_id) > 0
        ORDER BY (SELECT coalesce(sum(q.net_brl), 0) FROM quota_expense q JOIN mandate mm ON mm.id = q.mandate_id
                  WHERE mm.person_id = m.person_id) DESC
        LIMIT 1""")
    if not rows:
        check(False, "a senator with quota expenses exists to smoke-test")
        return
    person_id, name, uf = rows[0]
    status, person = await get(client, f"/api/v1/people/{person_id}")
    check(status == 200, f"senator person page /people/{person_id}", f"HTTP {status} ({name})")
    if status != 200:
        return
    check(person["role"] == "senator" and person["house"] == "senado", "senator role is Senador(a), never a deputy",
          f"role={person['role']} house={person['house']}")
    check(person["uf"] == uf, "senator UF is the Senado mandate's UF", f"{person['uf']} == {uf}")

    amend = (await sql("SELECT coalesce(sum(ap.value_brl), 0) FROM author au JOIN amendment a ON a.author_id = au.id "
                       "JOIN amendment_payment ap ON ap.amendment_id = a.id WHERE au.person_id = :p", p=person_id))[0][0]
    quota = (await sql("SELECT coalesce(sum(q.net_brl), 0) FROM mandate m JOIN quota_expense q ON q.mandate_id = m.id "
                       "WHERE m.person_id = :p", p=person_id))[0][0]
    stats = person["stats"]
    check(Decimal(str(stats["total_amendments_brl"])).quantize(Decimal("0.01")) == amend.quantize(Decimal("0.01")),
          "senator amendment total = independent recount", f"{stats['total_amendments_brl']} vs {amend}")
    check(Decimal(str(stats["total_quota_brl"])).quantize(Decimal("0.01")) == quota.quantize(Decimal("0.01")),
          "senator quota total = independent recount (Senado líquido)", f"{stats['total_quota_brl']} vs {quota}")
    check(stats["quota_camara_brl"] == 0 and stats["quota_senado_brl"] == stats["total_quota_brl"],
          "senator quota is all Senado, none Câmara")


async def main() -> int:
    async with lifespan_connections():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://smoke") as client:
            await current_urls(client)
            await data_profile(client)
    print(f"{len(FAILED)} check(s) failed" if FAILED else "all checks passed")
    return 1 if FAILED else 0


sys.exit(asyncio.run(main()))
