from contextlib import asynccontextmanager

import sqlalchemy
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.dependencies import engine, lifespan_connections, neo4j_driver
from app.queries.entity_ids import InvalidEntityId
from app.queries.errors import FilterNotApplicable, NotFound
from app.routers import (
    amendments, authors, companies, deputies, graph, indicators, meta, people, search, stats, suppliers,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with lifespan_connections():
        yield


app = FastAPI(
    title="Cotagraph API",
    description="Brazilian parliamentary spending transparency",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "X-Row-Count"],   # the indicator downloads (frontend reads both)
)

for module in (stats, deputies, graph, search, companies, people, authors, amendments, suppliers, indicators, meta):
    app.include_router(module.router, prefix="/api/v1")


# Query modules raise domain errors; HTTP status codes are decided once, here (ADR-020).
@app.exception_handler(NotFound)
async def not_found(_: Request, exc: NotFound) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(InvalidEntityId)
async def invalid_entity_id(_: Request, exc: InvalidEntityId) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(FilterNotApplicable)
async def filter_not_applicable(_: Request, exc: FilterNotApplicable) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.get("/health")
async def health():
    checks = {"neo4j": False, "pg": False}

    try:
        async with neo4j_driver.session() as session:
            await session.run("RETURN 1")
        checks["neo4j"] = True
    except Exception:
        pass

    try:
        async with engine.begin() as conn:
            await conn.execute(sqlalchemy.text("SELECT 1"))
        checks["pg"] = True
    except Exception:
        pass

    status = "ok" if all(checks.values()) else "degraded"
    return {"status": status, **checks}
