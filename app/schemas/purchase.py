"""
Purchase schemas — match frontend/src/types/purchase.ts exactly.

TypeScript shapes:
    PurchaseLineItem        → line_id, purchase_id, product_id, product_name?,
                              quantity, unit_cost, line_total, expiry_date
    Purchase                → purchase_id, purchase_date, reference_no, supplier_name,
                              supplier_contact, total_cost, notes, recorded_by,
                              created_at, items[]
    PurchaseCreateLineItem  → product_id, quantity, unit_cost, expiry_date?
    PurchaseCreateRequest   → purchase_date?, reference_no?, supplier_name,
                              supplier_contact?, notes?, items[]
"""
from __future__ import annotations

from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel


# ── Request schemas ────────────────────────────────────────────────────────────

class PurchaseItemCreate(BaseModel):
    product_id: str
    quantity: Decimal
    unit_cost: Decimal
    expiry_date: Optional[str] = None   # ISO date string "YYYY-MM-DD"


class PurchaseCreate(BaseModel):
    purchase_date: Optional[str] = None  # ISO datetime string; defaults to now
    reference_no: Optional[str] = None
    supplier_name: str
    supplier_contact: Optional[str] = None
    notes: Optional[str] = None
    items: List[PurchaseItemCreate]


# ── Response schemas ───────────────────────────────────────────────────────────

class PurchaseItemResponse(BaseModel):
    """Matches frontend PurchaseLineItem interface exactly."""
    line_id: str
    purchase_id: str
    product_id: str
    product_name: Optional[str] = None
    product_sku: Optional[str] = None
    quantity: float
    unit_cost: float
    line_total: float
    expiry_date: Optional[str] = None

    model_config = {"from_attributes": True}


class PurchaseResponse(BaseModel):
    """Matches frontend Purchase interface exactly."""
    purchase_id: str
    purchase_date: str
    reference_no: Optional[str] = None
    supplier_name: str
    supplier_contact: Optional[str] = None
    total_cost: float
    notes: Optional[str] = None
    recorded_by: str
    created_at: str
    items: List[PurchaseItemResponse] = []

    model_config = {"from_attributes": True}
