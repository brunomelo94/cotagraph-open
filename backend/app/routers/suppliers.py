"""`/suppliers/{supplier_id}` — any supplier by id, including named airlines without CNPJ
(graph id `supplier_{id}`, ADR-022 CC-2)."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db, get_neo4j
from app.queries import partners, suppliers
from app.queries.partners import PartnerPage
from app.queries.suppliers import SupplierPayerPage, SupplierProfile
from app.routers.params import IdPath

router = APIRouter(prefix="/suppliers", tags=["suppliers"])


@router.get("/{supplier_id}", response_model=SupplierProfile)
async def get_supplier(supplier_id: IdPath, db: AsyncSession = Depends(get_db), neo4j=Depends(get_neo4j)):
    return await suppliers.get_supplier(db, neo4j, supplier_id)


@router.get("/{supplier_id}/payers", response_model=SupplierPayerPage)
async def get_supplier_payers(
    supplier_id: IdPath,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    return await suppliers.supplier_payers(db, supplier_id, limit, offset)


@router.get("/{supplier_id}/partners", response_model=PartnerPage)
async def get_supplier_partners(
    supplier_id: IdPath,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    return await partners.list_partners(db, supplier_id, limit, offset)
