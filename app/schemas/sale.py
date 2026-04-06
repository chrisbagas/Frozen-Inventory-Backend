"""
Sale schemas — match frontend/src/types/sale.ts exactly.

TypeScript shapes:
    SaleLineItem        → line_id, sale_id, product_id, product_name?, quantity,
                          unit_price, line_total
    Sale                → sale_id, sale_date, reference_no, customer_name, notes,
                          total_amount, recorded_by, created_at, items[]
    SaleCreateLineItem  → product_id, quantity, unit_price
    SaleCreateRequest   → sale_date?, reference_no?, customer_name?, notes?, items[]
"""
from __future__ import annotations

from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel


# ── Request schemas ────────────────────────────────────────────────────────────

class SaleItemCreate(BaseModel):
    product_id: str
    quantity: Decimal
    unit_price: Decimal


class SaleCreate(BaseModel):
    sale_date: Optional[str] = None     # ISO datetime string; defaults to now
    reference_no: Optional[str] = None  # auto-generated if omitted
    customer_name: Optional[str] = None
    notes: Optional[str] = None
    status: Optional[str] = "completed"  # pending | completed | voided
    items: List[SaleItemCreate]


# ── Response schemas ───────────────────────────────────────────────────────────

class SaleItemResponse(BaseModel):
    """Matches frontend SaleLineItem interface exactly."""
    line_id: str
    sale_id: str
    product_id: str
    product_name: Optional[str] = None
    product_sku: Optional[str] = None
    quantity: float
    unit_price: float
    line_total: float

    model_config = {"from_attributes": True}


class SaleResponse(BaseModel):
    """Matches frontend Sale interface exactly."""
    sale_id: str
    sale_date: str
    reference_no: Optional[str] = None
    customer_name: Optional[str] = None
    notes: Optional[str] = None
    total_amount: float
    recorded_by: str
    created_at: str
    is_voided: bool = False
    status: str = "completed"
    items: List[SaleItemResponse] = []


class SaleStatusUpdate(BaseModel):
    status: str  # pending | completed | voided

    model_config = {"from_attributes": True}
