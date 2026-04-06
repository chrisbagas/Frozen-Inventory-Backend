"""
Purchases router.

Endpoints (all prefixed /api/purchases in main.py):
    GET  /     — list purchases with filters + pagination
    GET  /{id} — single purchase with items
    POST /     — record purchase (ATOMIC transaction + stock addition)

RBAC:
    admin  — full access
    staff  — record + view
    viewer — view only
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.auth import get_current_user, require_role
from app.db.base import get_db
from app.db.models import Product, Purchase, PurchaseItem, StockMovement


def _generate_reference(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:6].upper()}"
from app.schemas.purchase import (
    PurchaseCreate,
    PurchaseItemResponse,
    PurchaseResponse,
)

router = APIRouter()


# ── helpers ───────────────────────────────────────────────────────────────────

def _purchase_item_to_response(item: PurchaseItem) -> PurchaseItemResponse:
    product_name: Optional[str] = None
    product_sku: Optional[str] = None
    if item.product is not None:
        product_name = item.product.name
        product_sku = item.product.sku
    return PurchaseItemResponse(
        line_id=item.line_id,
        purchase_id=item.purchase_id,
        product_id=item.product_id,
        product_name=product_name,
        product_sku=product_sku,
        quantity=float(item.quantity),
        unit_cost=float(item.unit_cost),
        line_total=float(item.line_total),
        expiry_date=item.expiry_date.isoformat() if item.expiry_date else None,
    )


def _purchase_to_response(purchase: Purchase) -> PurchaseResponse:
    return PurchaseResponse(
        purchase_id=purchase.purchase_id,
        purchase_date=purchase.purchase_date.astimezone(timezone.utc).isoformat(),
        reference_no=purchase.reference_no,
        supplier_name=purchase.supplier_name,
        supplier_contact=purchase.supplier_contact,
        total_cost=float(purchase.total_cost),
        notes=purchase.notes,
        recorded_by=purchase.recorded_by,
        created_at=purchase.created_at.astimezone(timezone.utc).isoformat(),
        items=[_purchase_item_to_response(i) for i in (purchase.items or [])],
    )


# ── GET /purchases/suppliers ──────────────────────────────────────────────────

@router.get("/suppliers", response_model=list)
async def list_suppliers(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
) -> list:
    """Return distinct supplier names and their most recent contact from purchase history."""
    result = await db.execute(
        select(
            Purchase.supplier_name,
            func.max(Purchase.supplier_contact).label("supplier_contact"),
            func.count(Purchase.purchase_id).label("purchase_count"),
            func.max(Purchase.purchase_date).label("last_purchase"),
        )
        .group_by(Purchase.supplier_name)
        .order_by(func.max(Purchase.purchase_date).desc())
    )
    rows = result.all()
    return [
        {
            "supplier_name": r.supplier_name,
            "supplier_contact": r.supplier_contact,
            "purchase_count": r.purchase_count,
            "last_purchase": r.last_purchase.isoformat() if r.last_purchase else None,
        }
        for r in rows
    ]


# ── GET /purchases ─────────────────────────────────────────────────────────────

@router.get("/", response_model=dict)
async def list_purchases(
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    supplier_name: Optional[str] = Query(None),
    product_id: Optional[str] = Query(None),
    recorded_by: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
) -> dict:
    stmt = select(Purchase).options(
        selectinload(Purchase.items).selectinload(PurchaseItem.product)
    )

    if date_from:
        stmt = stmt.where(Purchase.purchase_date >= datetime.fromisoformat(date_from))
    if date_to:
        stmt = stmt.where(Purchase.purchase_date <= datetime.fromisoformat(date_to))
    if supplier_name:
        stmt = stmt.where(Purchase.supplier_name.ilike(f"%{supplier_name}%"))
    if recorded_by:
        stmt = stmt.where(Purchase.recorded_by == recorded_by)
    if product_id:
        from app.db.models import PurchaseItem as PI
        sub = select(PI.purchase_id).where(PI.product_id == product_id)
        stmt = stmt.where(Purchase.purchase_id.in_(sub))

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total: int = (await db.execute(count_stmt)).scalar_one()

    offset = (page - 1) * page_size
    stmt = stmt.order_by(Purchase.purchase_date.desc()).offset(offset).limit(page_size)
    result = await db.execute(stmt)
    purchases = result.scalars().all()

    return {
        "items": [_purchase_to_response(p) for p in purchases],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


# ── GET /purchases/{id} ───────────────────────────────────────────────────────

@router.get("/{purchase_id}", response_model=PurchaseResponse)
async def get_purchase(
    purchase_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
) -> PurchaseResponse:
    result = await db.execute(
        select(Purchase)
        .options(selectinload(Purchase.items).selectinload(PurchaseItem.product))
        .where(Purchase.purchase_id == purchase_id)
    )
    purchase = result.scalar_one_or_none()
    if not purchase:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Purchase not found"
        )
    return _purchase_to_response(purchase)


# ── POST /purchases ───────────────────────────────────────────────────────────

@router.post("/", response_model=PurchaseResponse, status_code=status.HTTP_201_CREATED)
async def create_purchase(
    payload: PurchaseCreate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_role("admin", "staff")),
) -> PurchaseResponse:
    """
    Record a new purchase.

    ATOMIC: locks each product row (SELECT FOR UPDATE), adds stock,
    creates StockMovement records — all in one transaction.
    """
    if not payload.items:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Purchase must have at least one item",
        )

    # ── Phase 1: Lock all products ─────────────────────────────────────────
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
        products[item.product_id] = product

    # ── Phase 2: Create Purchase header ────────────────────────────────────
    purchase_date: datetime
    if payload.purchase_date:
        parsed = datetime.fromisoformat(payload.purchase_date)
        purchase_date = parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    else:
        purchase_date = datetime.now(tz=timezone.utc)

    total_cost = Decimal("0")
    for item in payload.items:
        total_cost += item.quantity * item.unit_cost

    ref = payload.reference_no or _generate_reference("PUR")
    purchase = Purchase(
        purchase_date=purchase_date,
        reference_no=ref,
        supplier_name=payload.supplier_name,
        supplier_contact=payload.supplier_contact,
        total_cost=total_cost,
        notes=payload.notes,
        recorded_by=current_user["id"],
    )
    db.add(purchase)
    await db.flush()   # get purchase.purchase_id

    # ── Phase 3: Line items + stock additions + movements ──────────────────
    for item in payload.items:
        product = products[item.product_id]
        line_total = item.quantity * item.unit_cost

        # Parse expiry date for this purchase item
        item_expiry: Optional[date] = None
        if item.expiry_date:
            item_expiry = date.fromisoformat(item.expiry_date)

        purchase_item = PurchaseItem(
            purchase_id=purchase.purchase_id,
            product_id=item.product_id,
            quantity=item.quantity,
            unit_cost=item.unit_cost,
            line_total=line_total,
            expiry_date=item_expiry,
        )
        db.add(purchase_item)

        prev_qty = product.stock_quantity
        product.stock_quantity = prev_qty + item.quantity

        # Also update product expiry date if provided
        if item_expiry:
            product.expiry_date = item_expiry

        movement = StockMovement(
            product_id=item.product_id,
            source_type="purchase",
            source_id=purchase.purchase_id,
            quantity_change=item.quantity,
            resulting_balance=product.stock_quantity,
            reason=f"Purchase from {payload.supplier_name} "
                   f"({purchase.reference_no or purchase.purchase_id})",
            recorded_by=current_user["id"],
        )
        db.add(movement)

    await db.flush()

    # Reload with relationships for response
    result = await db.execute(
        select(Purchase)
        .options(selectinload(Purchase.items).selectinload(PurchaseItem.product))
        .where(Purchase.purchase_id == purchase.purchase_id)
    )
    purchase = result.scalar_one()
    return _purchase_to_response(purchase)
