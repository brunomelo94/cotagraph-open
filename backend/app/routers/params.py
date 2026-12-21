"""Shared path/query parameter bounds, so out-of-range integers are 422s instead of database 500s
(P3-3 review m1/n2). HTTP-only: no SQL or Cypher here (ADR-020)."""
from typing import Annotated

from fastapi import Path, Query

from app.queries.entity_ids import INT32_MAX

# A database id (person, author, supplier, Câmara id): bound as PostgreSQL int4.
IdPath = Annotated[int, Path(ge=1, le=INT32_MAX)]

# A year filter. 0 is accepted and means "all years", as legacy always treated it; routes
# normalise it with `year or None` before calling a query module. 10000+ would overflow make_date.
YearQuery = Annotated[int | None, Query(ge=0, le=9999, description="Year; 0 or absent = all years")]

# An amendment code: the 12-digit SIOP code, or the synthetic `SI-<hash8>` the loader derives when the CGU
# lists the emenda as "Sem informação" (ADR-019). Anything else is a 422, never a database lookup.
AmendmentCodePath = Annotated[str, Path(pattern=r"^(\d{12}|SI-[0-9a-f]{8})$")]

# An indicator code and the `row_key` of one of its rows (`supplier_12.2025`, `person_3.supplier_9`, ...): the
# shape is checked here, existence is a 404 from the query module.
IndicatorCodePath = Annotated[str, Path(pattern=r"^[a-z_]{1,40}$")]
RowKeyPath = Annotated[str, Path(pattern=r"^[a-z0-9_.]{1,120}$")]
