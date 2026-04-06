"""
Sales router.

Endpoints (all prefixed /api/sales in main.py):
    GET  /        — list sales with filters + pagination
    GET  /{id}    — single sale with items
    POST /        — record sale (ATOMIC transaction + stock deduction)
    POST /{id}/void — void a sale (admin only)

RBAC:
    admin  — full access
    staff  — record + view
    viewer — view only
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.auth import get_current_user, require_role
from app.db.base import get_db
from app.db.models import Product, Sale, SaleItem, StockMovement
from app.schemas.sale import SaleCreate, SaleItemResponse, SaleResponse, SaleStatusUpdate


def _generate_reference(prefix: str) -> str:
    """Generate a short reference like SAL-A3F2 or PUR-9B1C."""
    return f"{prefix}-{uuid.uuid4().hex[:6].upper()}"

router = APIRouter()


# ── helpers ───────────────────────────────────────────────────────────────────

def _sale_item_to_response(item: SaleItem) -> SaleItemResponse:
    product_name: Optional[str] = None
    product_sku: Optional[str] = None
    if item.product is not None:
        product_name = item.product.name
        product_sku = item.product.sku
    return SaleItemResponse(
        line_id=item.line_id,
        sale_id=item.sale_id,
        product_id=item.product_id,
        product_name=product_name,
        product_sku=product_sku,
        quantity=float(item.quantity),
        unit_price=float(item.unit_price),
        line_total=float(item.line_total),
    )


def _sale_to_response(sale: Sale) -> SaleResponse:
    return SaleResponse(
        sale_id=sale.sale_id,
        sale_date=sale.sale_date.astimezone(timezone.utc).isoformat(),
        reference_no=sale.reference_no,
        customer_name=sale.customer_name,
        notes=sale.notes,
        total_amount=float(sale.total_amount),
        recorded_by=sale.recorded_by,
        created_at=sale.created_at.astimezone(timezone.utc).isoformat(),
        is_voided=sale.is_voided,
        status=getattr(sale, "status", "voided" if sale.is_voided else "completed"),
        items=[_sale_item_to_response(i) for i in (sale.items or [])],
    )


# ── GET /sales ────────────────────────────────────────────────────────────────

@router.get("/customers", response_model=list)
async def list_customers(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
) -> list:
    result = await db.execute(
        select(Sale.customer_name)
        .where(Sale.customer_name.isnot(None))
        .where(Sale.customer_name != "")
        .group_by(Sale.customer_name)
        .order_by(func.max(Sale.sale_date).desc())
        .limit(50)
    )
    return [r[0] for r in result.all()]


@router.get("/", response_model=dict)
async def list_sales(
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    recorded_by: Optional[str] = Query(None),
    product_id: Optional[str] = Query(None),
    customer_name: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
) -> dict:
    stmt = (
        select(Sale)
        .options(selectinload(Sale.items).selectinload(SaleItem.product))
        .where(Sale.is_voided == False)
    )

    if date_from:
        stmt = stmt.where(Sale.sale_date >= datetime.fromisoformat(date_from))
    if date_to:
        stmt = stmt.where(Sale.sale_date <= datetime.fromisoformat(date_to))
    if recorded_by:
        stmt = stmt.where(Sale.recorded_by == recorded_by)
    if customer_name:
        stmt = stmt.where(Sale.customer_name.ilike(f"%{customer_name}%"))
    if status:
        stmt = stmt.where(Sale.status == status)
    if product_id:
        # Filter sales that contain the given product
        from app.db.models import SaleItem as SI
        sub = select(SI.sale_id).where(SI.product_id == product_id)
        stmt = stmt.where(Sale.sale_id.in_(sub))

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total: int = (await db.execute(count_stmt)).scalar_one()

    offset = (page - 1) * page_size
    stmt = stmt.order_by(Sale.sale_date.desc()).offset(offset).limit(page_size)
    result = await db.execute(stmt)
    sales = result.scalars().all()

    return {
        "items": [_sale_to_response(s) for s in sales],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


# ── GET /sales/{id} ───────────────────────────────────────────────────────────

@router.get("/{sale_id}", response_model=SaleResponse)
async def get_sale(
    sale_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
) -> SaleResponse:
    result = await db.execute(
        select(Sale)
        .options(selectinload(Sale.items).selectinload(SaleItem.product))
        .where(Sale.sale_id == sale_id)
    )
    sale = result.scalar_one_or_none()
    if not sale:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sale not found")
    return _sale_to_response(sale)


# ── POST /sales ───────────────────────────────────────────────────────────────

@router.post("/", response_model=SaleResponse, status_code=status.HTTP_201_CREATED)
async def create_sale(
    payload: SaleCreate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_role("admin", "staff")),
) -> SaleResponse:
    """
    Record a new sale.

    ATOMIC: locks each product row (SELECT FOR UPDATE), verifies sufficient stock,
    deducts stock, creates StockMovement records — all in one transaction.
    """
    if not payload.items:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Sale must have at least one item",
        )

    # ── Phase 1: Lock and validate all products ────────────────────────────
    products: dict[str, Product] = {}
    for item in payload.items:
        result = await db.execute(
            select(Product)
            .where(Product.product_id == item.product_id)
            .with_for_update()
        )
        product = result.scalar_one_or_none()
        if not product:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Product '{item.product_id}' not found",
            )
        if not product.is_active:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Product '{product.name}' is inactive",
            )
        if product.stock_quantity < item.quantity:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Insufficient stock for '{product.name}'. "
                    f"Available: {float(product.stock_quantity)}, "
                    f"Requested: {float(item.quantity)}"
                ),
            )
        products[item.product_id] = product

    # ── Phase 2: Create Sale header ────────────────────────────────────────
    sale_date: datetime
    if payload.sale_date:
        parsed = datetime.fromisoformat(payload.sale_date)
        # Treat naive datetimes (date-only strings like "2026-04-06") as UTC
        sale_date = parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    else:
        sale_date = datetime.now(tz=timezone.utc)

    total_amount = Decimal("0")
    for item in payload.items:
        total_amount += item.quantity * item.unit_price

    ref = payload.reference_no or _generate_reference("SAL")
    sale_status = payload.status if payload.status in ("pending", "completed", "voided") else "completed"
    sale = Sale(
        sale_date=sale_date,
        reference_no=ref,
        customer_name=payload.customer_name,
        notes=payload.notes,
        total_amount=total_amount,
        recorded_by=current_user["id"],
        is_voided=(sale_status == "voided"),
        status=sale_status,
    )
    db.add(sale)
    await db.flush()   # get sale.sale_id

    # ── Phase 3: Line items + stock deductions + movements ─────────────────
    sale_items: list[SaleItem] = []
    for item in payload.items:
        product = products[item.product_id]
        line_total = item.quantity * item.unit_price

        sale_item = SaleItem(
            sale_id=sale.sale_id,
            product_id=item.product_id,
            quantity=item.quantity,
            unit_price=item.unit_price,
            line_total=line_total,
        )
        db.add(sale_item)

        prev_qty = product.stock_quantity
        product.stock_quantity = prev_qty - item.quantity

        movement = StockMovement(
            product_id=item.product_id,
            source_type="sale",
            source_id=sale.sale_id,
            quantity_change=-item.quantity,
            resulting_balance=product.stock_quantity,
            reason=f"Sale {sale.reference_no or sale.sale_id}",
            recorded_by=current_user["id"],
        )
        db.add(movement)
        sale_items.append(sale_item)

    await db.flush()

    # Reload with relationships for response
    result = await db.execute(
        select(Sale)
        .options(selectinload(Sale.items).selectinload(SaleItem.product))
        .where(Sale.sale_id == sale.sale_id)
    )
    sale = result.scalar_one()
    return _sale_to_response(sale)


# ── POST /sales/{id}/void ─────────────────────────────────────────────────────

@router.post("/{sale_id}/void", status_code=status.HTTP_204_NO_CONTENT)
async def void_sale(
    sale_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_role("admin")),
) -> None:
    """Void a sale (admin only). Does NOT reverse stock — manual adjustment required."""
    result = await db.execute(select(Sale).where(Sale.sale_id == sale_id))
    sale = result.scalar_one_or_none()
    if not sale:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sale not found")
    if sale.is_voided:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Sale is already voided",
        )
    sale.is_voided = True
    sale.status = "voided"
    await db.flush()


# ── PATCH /sales/{id}/status ──────────────────────────────────────────────────

@router.patch("/{sale_id}/status", response_model=SaleResponse)
async def update_sale_status(
    sale_id: str,
    payload: SaleStatusUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_role("admin", "staff")),
) -> SaleResponse:
    """Update the status of a sale (pending / completed / voided)."""
    if payload.status not in ("pending", "completed", "voided"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="status must be one of: pending, completed, voided",
        )
    result = await db.execute(
        select(Sale)
        .options(selectinload(Sale.items).selectinload(SaleItem.product))
        .where(Sale.sale_id == sale_id)
    )
    sale = result.scalar_one_or_none()
    if not sale:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sale not found")
    sale.status = payload.status
    sale.is_voided = (payload.status == "voided")
    await db.flush()
    await db.refresh(sale)
    return _sale_to_response(sale)
