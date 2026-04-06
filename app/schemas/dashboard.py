"""
Dashboard schemas — match frontend/src/types/stock.ts → DashboardSummary.

TypeScript shape:
    DashboardSummary → total_products, low_stock_count, todays_sales_total,
                       todays_purchases_total, expiring_soon[], recent_activity[]
"""
from __future__ import annotations

from typing import List

from pydantic import BaseModel

from app.schemas.product import ProductResponse
from app.schemas.stock import StockMovementResponse


class DashboardStats(BaseModel):
    """Matches frontend DashboardSummary interface exactly."""
    total_products: int
    low_stock_count: int
    todays_sales_total: float
    todays_purchases_total: float
    expiring_soon: List[ProductResponse] = []
    low_stock_items: List[ProductResponse] = []
    recent_activity: List[StockMovementResponse] = []
