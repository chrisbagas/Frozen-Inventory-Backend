"""
Stock router.

Endpoints (all prefixed /api/stock in main.py):
    GET  /movements — list stock movements with filters + pagination
    POST /adjust    — manual stock adjustment (ATOMIC)

RBAC:
    admin  — full access
    staff  — adjust + view
    viewer — view only
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.auth import get_current_user, require_role
from app.db.base import get_db
from app.db.models import Product, Purchase, Sale, StockMovement
from app.schemas.stock import StockAdjustment, StockMovementResponse

router = APIRouter()


# ── helpers ───────────────────────────────────────────────────────────────────

def _movement_to_response(
    m: StockMovement,
    sale_map: dict | None = None,
    purchase_map: dict | None = None,
) -> StockMovementResponse:
    product_name: Optional[str] = None
    product_sku: Optional[str] = None
    if m.product is not None:
        product_name = m.product.name
        product_sku = m.product.sku

    source_reference: Optional[str] = None
    party_name: Optional[str] = None
    if m.source_type == "sale" and m.source_id and sale_map:
        sale = sale_map.get(m.source_id)
        if sale:
            source_reference = sale.reference_no
            party_name = sale.customer_name
    elif m.source_type == "purchase" and m.source_id and purchase_map:
        purchase = purchase_map.get(m.source_id)
        if purchase:
            source_reference = purchase.reference_no
            party_name = purchase.supplier_name

    return StockMovementResponse(
        id=m.id,
        product_id=m.product_id,
        product_name=product_name,
        product_sku=product_sku,
        source_type=m.source_type,
        source_id=m.source_id,
        source_reference=source_reference,
        party_name=party_name,
        quantity_change=float(m.quantity_change),
        resulting_balance=float(m.resulting_balance),
        reason=m.reason,
        recorded_by=m.recorded_by,
        created_at=m.created_at.astimezone(timezone.utc).isoformat(),
    )


# ── GET /stock/movements ──────────────────────────────────────────────────────

@router.get("/movements", response_model=dict)
async def list_movements(
    product_id: Optional[str] = Query(None),
    product_name: Optional[str] = Query(None),
    source_type: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
) -> dict:
    stmt = select(StockMovement).options(
        selectinload(StockMovement.product)
    )

    if product_id:
        stmt = stmt.where(StockMovement.product_id == product_id)
    if product_name:
        stmt = stmt.join(StockMovement.product).where(
            Product.name.ilike(f"%{product_name}%")
        )
    if source_type:
        stmt = stmt.where(StockMovement.source_type == source_type)
    if date_from:
        stmt = stmt.where(StockMovement.created_at >= datetime.fromisoformat(date_from))
    if date_to:
        stmt = stmt.where(StockMovement.created_at <= datetime.fromisoformat(date_to))

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total: int = (await db.execute(count_stmt)).scalar_one()

    offset = (page - 1) * page_size
    stmt = stmt.order_by(StockMovement.created_at.desc()).offset(offset).limit(page_size)
    result = await db.execute(stmt)
    movements = result.scalars().all()

    # Bulk-load sale/purchase context for richer export data
    sale_ids = [m.source_id for m in movements if m.source_type == "sale" and m.source_id]
    purchase_ids = [m.source_id for m in movements if m.source_type == "purchase" and m.source_id]

    sale_map: dict = {}
    if sale_ids:
        sale_rows = await db.execute(
            select(Sale.sale_id, Sale.reference_no, Sale.customer_name)
            .where(Sale.sale_id.in_(sale_ids))
        )
        sale_map = {r.sale_id: r for r in sale_rows.all()}

    purchase_map: dict = {}
    if purchase_ids:
        purchase_rows = await db.execute(
            select(Purchase.purchase_id, Purchase.reference_no, Purchase.supplier_name)
            .where(Purchase.purchase_id.in_(purchase_ids))
        )
        purchase_map = {r.purchase_id: r for r in purchase_rows.all()}

    return {
        "items": [_movement_to_response(m, sale_map, purchase_map) for m in movements],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


# ── POST /stock/adjust ────────────────────────────────────────────────────────

@router.post("/adjust", response_model=StockMovementResponse, status_code=status.HTTP_201_CREATED)
async def adjust_stock(
    payload: StockAdjustment,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_role("admin", "staff")),
) -> StockMovementResponse:
    """
    Perform a manual stock adjustment.

    ATOMIC: locks product row (SELECT FOR UPDATE), applies the quantity_change,
    creates a StockMovement record.

    quantity_change:
        positive → stock added (e.g. +10 for a stock count correction)
        negative → stock removed (e.g. -5 for wastage / shrinkage)
    """
    result = await db.execute(
        select(Product)
        .where(Product.product_id == payload.product_id)
        .with_for_update()
    )
    product = result.scalar_one_or_none()
    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Product '{payload.product_id}' not found",
        )

    new_balance = product.stock_quantity + payload.quantity_change
    if new_balance < 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Adjustment would result in negative stock for '{product.name}'. "
                f"Current balance: {float(product.stock_quantity)}, "
                f"Requested change: {float(payload.quantity_change)}"
            ),
        )

    product.stock_quantity = new_balance

    movement = StockMovement(
        product_id=payload.product_id,
        source_type="manual_adjustment",
        source_id=None,
        quantity_change=payload.quantity_change,
        resulting_balance=new_balance,
        reason=payload.reason,
        recorded_by=current_user["id"],
    )
    db.add(movement)
    await db.flush()
    await db.refresh(movement)

    # Reload with product relationship
    result = await db.execute(
        select(StockMovement)
        .options(selectinload(StockMovement.product))
        .where(StockMovement.id == movement.id)
    )
    movement = result.scalar_one()
    return _movement_to_response(movement)
