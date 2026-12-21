"""`/companies/{cnpj}` — company profile and payers: the CNPJ resolves to its supplier
(`supplier_totals`, ADR-022); the URL is the CNPJ compatibility alias of `/suppliers/{id}`."""
from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db, get_neo4j
from app.queries import partners, suppliers
from app.queries.partners import PartnerPage

router = APIRouter(prefix="/companies", tags=["companies"])

CNPJ_PATTERN = r"^\d{14}$"


@router.get("/{cnpj}")
async def get_company(
    cnpj: str = Path(pattern=CNPJ_PATTERN),
    db: AsyncSession = Depends(get_db),
    neo4j=Depends(get_neo4j),
):
    return await suppliers.get_supplier(db, neo4j, await suppliers.supplier_id_for_cnpj(db, cnpj))


@router.get("/{cnpj}/payers")
async def get_company_payers(
    cnpj: str = Path(pattern=CNPJ_PATTERN),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    supplier_id = await suppliers.supplier_id_for_cnpj(db, cnpj)
    return await suppliers.supplier_payers(db, supplier_id, limit, offset)


@router.get("/{cnpj}/partners", response_model=PartnerPage)
async def get_company_partners(
    cnpj: str = Path(pattern=CNPJ_PATTERN),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    supplier_id = await suppliers.supplier_id_for_cnpj(db, cnpj)
    return await partners.list_partners(db, supplier_id, limit, offset)
