"""
Stock schemas — match frontend/src/types/stock.ts exactly.

TypeScript shapes:
    StockMovement   → id, product_id, product_name?, source_type, source_id,
                      quantity_change, resulting_balance, reason, recorded_by,
                      created_at
"""
from __future__ import annotations

from decimal import Decimal
from typing import Optional

from pydantic import BaseModel


# ── Request schemas ────────────────────────────────────────────────────────────

class StockAdjustment(BaseModel):
    product_id: str
    quantity_change: Decimal     # positive = add stock, negative = remove stock
    reason: Optional[str] = None


# ── Response schemas ───────────────────────────────────────────────────────────

class StockMovementResponse(BaseModel):
    """Matches frontend StockMovement interface exactly."""
    id: str
    product_id: str
    product_name: Optional[str] = None
    product_sku: Optional[str] = None
    source_type: str               # "sale" | "purchase" | "manual_adjustment"
    source_id: Optional[str] = None
    source_reference: Optional[str] = None   # sale/purchase reference_no
    party_name: Optional[str] = None         # customer_name (sale) | supplier_name (purchase)
    quantity_change: float
    resulting_balance: float
    reason: Optional[str] = None
    recorded_by: str
    created_at: str

    model_config = {"from_attributes": True}
