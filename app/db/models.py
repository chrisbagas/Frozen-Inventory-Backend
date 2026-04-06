"""
SQLAlchemy ORM models for FrostTrack.

Field names are kept in sync with the frontend TypeScript types in:
  frontend/src/types/auth.ts
  frontend/src/types/product.ts
  frontend/src/types/sale.ts
  frontend/src/types/purchase.ts
  frontend/src/types/stock.ts
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.types import TypeDecorator, VARCHAR


class StringUUID(TypeDecorator):
    """UUID stored as text — avoids asyncpg 'text = uuid' mismatch."""
    impl = VARCHAR
    cache_ok = True

    def __init__(self) -> None:
        super().__init__(length=36)

    def process_bind_param(self, value, dialect):  # type: ignore[override]
        return str(value) if value is not None else None

    def process_result_value(self, value, dialect):  # type: ignore[override]
        return str(value) if value is not None else None
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

# ─────────────────────────────────────────────────────────────────────────────
# Helper
# ─────────────────────────────────────────────────────────────────────────────

def _uuid() -> str:
    return str(uuid.uuid4())


# ─────────────────────────────────────────────────────────────────────────────
# User
# Matches: frontend/src/types/auth.ts → User
# ─────────────────────────────────────────────────────────────────────────────

class User(Base):
    """
    Application user, linked to a Supabase Auth identity (auth.users).

    Frontend shape:
        id, email, name, role, is_active, created_at
    """

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(
        StringUUID(), primary_key=True, default=_uuid
    )
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    # "name" matches the frontend User.name field (full display name)
    name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    role: Mapped[str] = mapped_column(
        Enum("admin", "staff", "viewer", name="user_role"),
        nullable=False,
        default="staff",
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Relationships
    sales: Mapped[list["Sale"]] = relationship(back_populates="recorder")
    purchases: Mapped[list["Purchase"]] = relationship(back_populates="recorder")
    stock_movements: Mapped[list["StockMovement"]] = relationship(back_populates="recorder")


# ─────────────────────────────────────────────────────────────────────────────
# Product
# Matches: frontend/src/types/product.ts → Product
# ─────────────────────────────────────────────────────────────────────────────

class Product(Base):
    """
    Master product catalog entry.

    Frontend shape:
        product_id, name, sku, category, sub_category, unit,
        cost_price, selling_price, stock_quantity, min_stock_level,
        expiry_date, is_active, image_url, image_enabled,
        created_at, updated_at
    """

    __tablename__ = "products"

    # PK matches TypeScript: product_id (not plain "id")
    product_id: Mapped[str] = mapped_column(
        StringUUID(), primary_key=True, default=_uuid
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    sku: Mapped[str] = mapped_column(String(100), nullable=False, unique=True, index=True)
    category: Mapped[str] = mapped_column(
        Enum("frozen_food", "fish_product", name="product_category"),
        nullable=False,
    )
    sub_category: Mapped[str | None] = mapped_column(String(100), nullable=True)
    unit: Mapped[str] = mapped_column(String(50), nullable=False)
    cost_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, default=0)
    selling_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, default=0)
    stock_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False, default=0)
    min_stock_level: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False, default=0)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Denormalized image fields — populated via a JOIN on ProductImage in queries
    # Stored directly on the product row for performance (single-image-per-product pattern)
    image_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    image_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Relationships
    images: Mapped[list["ProductImage"]] = relationship(
        back_populates="product", cascade="all, delete-orphan"
    )
    sale_items: Mapped[list["SaleItem"]] = relationship(back_populates="product")
    purchase_items: Mapped[list["PurchaseItem"]] = relationship(back_populates="product")
    stock_movements: Mapped[list["StockMovement"]] = relationship(back_populates="product")


# ─────────────────────────────────────────────────────────────────────────────
# ProductImage
# Matches: PRD §5.2.4 image data model
# ─────────────────────────────────────────────────────────────────────────────

class ProductImage(Base):
    """
    Image record linked to a product.

    PRD fields: image_id, product_id, image_url, image_type, image_enabled, uploaded_at
    """

    __tablename__ = "product_images"

    image_id: Mapped[str] = mapped_column(
        StringUUID(), primary_key=True, default=_uuid
    )
    product_id: Mapped[str] = mapped_column(
        StringUUID(),
        ForeignKey("products.product_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    image_url: Mapped[str] = mapped_column(Text, nullable=False)
    image_type: Mapped[str] = mapped_column(
        Enum("custom", "default", name="image_type"),
        nullable=False,
        default="custom",
    )
    image_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Relationships
    product: Mapped["Product"] = relationship(back_populates="images")


# ─────────────────────────────────────────────────────────────────────────────
# Sale + SaleItem
# Matches: frontend/src/types/sale.ts → Sale, SaleLineItem
# ─────────────────────────────────────────────────────────────────────────────

class Sale(Base):
    """
    Sale header record.

    Frontend shape:
        sale_id, sale_date, reference_no, customer_name, notes,
        total_amount, recorded_by, created_at, items[]
    """

    __tablename__ = "sales"

    sale_id: Mapped[str] = mapped_column(
        StringUUID(), primary_key=True, default=_uuid
    )
    sale_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    reference_no: Mapped[str | None] = mapped_column(String(100), nullable=True)
    customer_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    # "recorded_by" matches frontend Sale.recorded_by
    recorded_by: Mapped[str] = mapped_column(
        StringUUID(),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    is_voided: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # status: pending → completed → voided; is_voided kept for backward compat
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="completed"
    )

    # Relationships
    recorder: Mapped["User"] = relationship(back_populates="sales")
    items: Mapped[list["SaleItem"]] = relationship(
        back_populates="sale", cascade="all, delete-orphan"
    )


class SaleItem(Base):
    """
    Sale line item.

    Frontend shape (SaleLineItem):
        line_id, sale_id, product_id, product_name (computed), quantity,
        unit_price, line_total
    """

    __tablename__ = "sale_items"

    line_id: Mapped[str] = mapped_column(
        StringUUID(), primary_key=True, default=_uuid
    )
    sale_id: Mapped[str] = mapped_column(
        StringUUID(),
        ForeignKey("sales.sale_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[str] = mapped_column(
        StringUUID(),
        ForeignKey("products.product_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    # Relationships
    sale: Mapped["Sale"] = relationship(back_populates="items")
    product: Mapped["Product"] = relationship(back_populates="sale_items")


# ─────────────────────────────────────────────────────────────────────────────
# Purchase + PurchaseItem
# Matches: frontend/src/types/purchase.ts → Purchase, PurchaseLineItem
# ─────────────────────────────────────────────────────────────────────────────

class Purchase(Base):
    """
    Purchase header record.

    Frontend shape:
        purchase_id, purchase_date, reference_no, supplier_name,
        supplier_contact, total_cost, notes, recorded_by, created_at, items[]
    """

    __tablename__ = "purchases"

    purchase_id: Mapped[str] = mapped_column(
        StringUUID(), primary_key=True, default=_uuid
    )
    purchase_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    reference_no: Mapped[str | None] = mapped_column(String(100), nullable=True)
    supplier_name: Mapped[str] = mapped_column(String(255), nullable=False)
    supplier_contact: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # "total_cost" matches frontend Purchase.total_cost
    total_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_by: Mapped[str] = mapped_column(
        StringUUID(),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Relationships
    recorder: Mapped["User"] = relationship(back_populates="purchases")
    items: Mapped[list["PurchaseItem"]] = relationship(
        back_populates="purchase", cascade="all, delete-orphan"
    )


class PurchaseItem(Base):
    """
    Purchase line item.

    Frontend shape (PurchaseLineItem):
        line_id, purchase_id, product_id, product_name (computed), quantity,
        unit_cost, line_total, expiry_date
    """

    __tablename__ = "purchase_items"

    line_id: Mapped[str] = mapped_column(
        StringUUID(), primary_key=True, default=_uuid
    )
    purchase_id: Mapped[str] = mapped_column(
        StringUUID(),
        ForeignKey("purchases.purchase_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_id: Mapped[str] = mapped_column(
        StringUUID(),
        ForeignKey("products.product_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    # "unit_cost" matches frontend PurchaseLineItem.unit_cost (NOT unit_price)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    # Relationships
    purchase: Mapped["Purchase"] = relationship(back_populates="items")
    product: Mapped["Product"] = relationship(back_populates="purchase_items")


# ─────────────────────────────────────────────────────────────────────────────
# StockMovement
# Matches: frontend/src/types/stock.ts → StockMovement
# ─────────────────────────────────────────────────────────────────────────────

class StockMovement(Base):
    """
    Append-only audit log of every stock change.

    Frontend shape:
        id, product_id, product_name (computed), source_type, source_id,
        quantity_change, resulting_balance, reason, recorded_by, created_at
    """

    __tablename__ = "stock_movements"

    # "id" matches frontend StockMovement.id (plain id, not movement_id)
    id: Mapped[str] = mapped_column(
        StringUUID(), primary_key=True, default=_uuid
    )
    product_id: Mapped[str] = mapped_column(
        StringUUID(),
        ForeignKey("products.product_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    # "source_type" matches frontend StockMovement.source_type
    source_type: Mapped[str] = mapped_column(
        Enum("sale", "purchase", "manual_adjustment", name="stock_movement_source"),
        nullable=False,
    )
    # "source_id" matches frontend StockMovement.source_id (FK to sale_id / purchase_id)
    source_id: Mapped[str | None] = mapped_column(StringUUID(), nullable=True)
    # "quantity_change" matches frontend StockMovement.quantity_change
    quantity_change: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    # "resulting_balance" matches frontend StockMovement.resulting_balance
    resulting_balance: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_by: Mapped[str] = mapped_column(
        StringUUID(),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Relationships
    product: Mapped["Product"] = relationship(back_populates="stock_movements")
    recorder: Mapped["User"] = relationship(back_populates="stock_movements")
