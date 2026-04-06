"""
Dashboard router.

Endpoints (prefixed /api/dashboard in main.py):
    GET /summary — aggregated stats for the dashboard

Matches frontend/src/services/stock.ts → stockService.getDashboardSummary()
which calls GET /dashboard/summary and returns DashboardSummary.

TypeScript DashboardSummary shape:
    total_products, low_stock_count, todays_sales_total,
    todays_purchases_total, expiring_soon[], recent_activity[]
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.auth import get_current_user
from app.db.base import get_db
from app.db.models import Product, Purchase, Sale, StockMovement
from app.schemas.dashboard import DashboardStats
from app.schemas.product import ProductResponse
from app.schemas.stock import StockMovementResponse
from app.routers.products import _product_to_response
from app.routers.stock import _movement_to_response

router = APIRouter()

EXPIRY_SOON_DAYS = 30
RECENT_ACTIVITY_LIMIT = 10


@router.get("/summary", response_model=DashboardStats)
async def get_dashboard_summary(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
) -> DashboardStats:
    """Return aggregated statistics for the main dashboard."""
    today_start = datetime.combine(date.today(), datetime.min.time(), tzinfo=timezone.utc)
    today_end = today_start + timedelta(days=1)

    # ── Total active products ─────────────────────────────────────────────────
    total_result = await db.execute(
        select(func.count()).where(Product.is_active == True)
    )
    total_products: int = total_result.scalar_one()

    # ── Low stock count ───────────────────────────────────────────────────────
    low_stock_result = await db.execute(
        select(func.count()).where(
            Product.is_active == True,
            Product.stock_quantity <= Product.min_stock_level,
        )
    )
    low_stock_count: int = low_stock_result.scalar_one()

    # ── Today's sales total ───────────────────────────────────────────────────
    # Use created_at (always UTC server time) to avoid timezone parsing issues
    # with user-supplied sale_date values.
    sales_result = await db.execute(
        select(func.coalesce(func.sum(Sale.total_amount), 0)).where(
            Sale.is_voided == False,
            Sale.created_at >= today_start,
            Sale.created_at < today_end,
        )
    )
    todays_sales_total: float = float(sales_result.scalar_one())

    # ── Today's purchases total ───────────────────────────────────────────────
    purchases_result = await db.execute(
        select(func.coalesce(func.sum(Purchase.total_cost), 0)).where(
            Purchase.created_at >= today_start,
            Purchase.created_at < today_end,
        )
    )
    todays_purchases_total: float = float(purchases_result.scalar_one())

    # ── Products expiring soon ────────────────────────────────────────────────
    cutoff = date.today() + timedelta(days=EXPIRY_SOON_DAYS)
    expiring_result = await db.execute(
        select(Product).where(
            Product.is_active == True,
            Product.expiry_date != None,
            Product.expiry_date <= cutoff,
        ).order_by(Product.expiry_date)
    )
    expiring_products = expiring_result.scalars().all()
    expiring_soon: list[ProductResponse] = [_product_to_response(p) for p in expiring_products]

    # ── Low stock items ───────────────────────────────────────────────────────
    low_stock_result = await db.execute(
        select(Product).where(
            Product.is_active == True,
            Product.stock_quantity <= Product.min_stock_level,
        ).order_by(Product.stock_quantity)
        .limit(20)
    )
    low_stock_products = low_stock_result.scalars().all()
    low_stock_items: list[ProductResponse] = [_product_to_response(p) for p in low_stock_products]

    # ── Recent stock movements ────────────────────────────────────────────────
    movements_result = await db.execute(
        select(StockMovement)
        .options(selectinload(StockMovement.product))
        .order_by(StockMovement.created_at.desc())
        .limit(RECENT_ACTIVITY_LIMIT)
    )
    movements = movements_result.scalars().all()
    recent_activity: list[StockMovementResponse] = [_movement_to_response(m) for m in movements]

    return DashboardStats(
        total_products=total_products,
        low_stock_count=low_stock_count,
        todays_sales_total=todays_sales_total,
        todays_purchases_total=todays_purchases_total,
        expiring_soon=expiring_soon,
        low_stock_items=low_stock_items,
        recent_activity=recent_activity,
    )
