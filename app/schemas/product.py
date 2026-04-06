"""
Product schemas — match frontend/src/types/product.ts exactly.

TypeScript shapes:
    Product             → product_id, name, sku, category, sub_category, unit,
                          cost_price, selling_price, stock_quantity, min_stock_level,
                          expiry_date, is_active, image_url, image_enabled,
                          created_at, updated_at
    ProductCreateRequest → name, sku, category, sub_category?, unit, cost_price,
                           selling_price, stock_quantity, min_stock_level, expiry_date?
    ProductUpdateRequest → Partial<ProductCreateRequest>
"""
from __future__ import annotations

from decimal import Decimal
from typing import Optional

from pydantic import BaseModel


# ── Request schemas ────────────────────────────────────────────────────────────

class ProductCreate(BaseModel):
    name: str
    sku: str
    category: str                    # "frozen_food" | "fish_product"
    sub_category: Optional[str] = None
    unit: str
    cost_price: Decimal
    selling_price: Decimal
    stock_quantity: Decimal = Decimal("0")
    min_stock_level: Decimal = Decimal("0")
    expiry_date: Optional[str] = None   # ISO date string "YYYY-MM-DD"


class ProductUpdate(BaseModel):
    name: Optional[str] = None
    sku: Optional[str] = None
    category: Optional[str] = None
    sub_category: Optional[str] = None
    unit: Optional[str] = None
    cost_price: Optional[Decimal] = None
    selling_price: Optional[Decimal] = None
    stock_quantity: Optional[Decimal] = None
    min_stock_level: Optional[Decimal] = None
    expiry_date: Optional[str] = None
    is_active: Optional[bool] = None
    image_enabled: Optional[bool] = None


# ── Response schemas ───────────────────────────────────────────────────────────

class ProductResponse(BaseModel):
    """Matches frontend Product interface exactly."""
    product_id: str
    name: str
    sku: str
    category: str
    sub_category: Optional[str] = None
    unit: str
    cost_price: float
    selling_price: float
    stock_quantity: float
    min_stock_level: float
    expiry_date: Optional[str] = None
    is_active: bool
    image_url: Optional[str] = None
    image_enabled: bool
    created_at: str
    updated_at: str

    model_config = {"from_attributes": True}


class ImageUploadResponse(BaseModel):
    """Returned by POST /products/{id}/image."""
    image_url: str
    image_id: str


class ImageToggleRequest(BaseModel):
    enabled: bool
