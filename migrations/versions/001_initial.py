"""Initial schema — create all FrostTrack tables.

Revision ID: 001
Revises:
Create Date: 2026-04-06

Tables created:
  - users
  - products
  - product_images
  - sales
  - sale_items
  - purchases
  - purchase_items
  - stock_movements

ENUM types created:
  - user_role         (admin, staff, viewer)
  - product_category  (frozen_food, fish_product)
  - image_type        (custom, default)
  - stock_movement_source (sale, purchase, manual_adjustment)
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── ENUM types ────────────────────────────────────────────────────────────
    user_role = sa.Enum("admin", "staff", "viewer", name="user_role")
    product_category = sa.Enum("frozen_food", "fish_product", name="product_category")
    image_type = sa.Enum("custom", "default", name="image_type")
    stock_movement_source = sa.Enum(
        "sale", "purchase", "manual_adjustment", name="stock_movement_source"
    )

    user_role.create(op.get_bind(), checkfirst=True)
    product_category.create(op.get_bind(), checkfirst=True)
    image_type.create(op.get_bind(), checkfirst=True)
    stock_movement_source.create(op.get_bind(), checkfirst=True)

    # ── users ─────────────────────────────────────────────────────────────────
    op.create_table(
        "users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("name", sa.String(255), nullable=False, server_default=""),
        sa.Column(
            "role",
            sa.Enum("admin", "staff", "viewer", name="user_role", create_type=False),
            nullable=False,
            server_default="staff",
        ),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_users_email", "users", ["email"])

    # ── products ──────────────────────────────────────────────────────────────
    op.create_table(
        "products",
        sa.Column("product_id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("sku", sa.String(100), nullable=False, unique=True),
        sa.Column(
            "category",
            sa.Enum("frozen_food", "fish_product", name="product_category", create_type=False),
            nullable=False,
        ),
        sa.Column("sub_category", sa.String(100), nullable=True),
        sa.Column("unit", sa.String(50), nullable=False),
        sa.Column("cost_price", sa.Numeric(10, 2), nullable=False, server_default="0"),
        sa.Column("selling_price", sa.Numeric(10, 2), nullable=False, server_default="0"),
        sa.Column("stock_quantity", sa.Numeric(12, 3), nullable=False, server_default="0"),
        sa.Column("min_stock_level", sa.Numeric(12, 3), nullable=False, server_default="0"),
        sa.Column("expiry_date", sa.Date, nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column("image_url", sa.Text, nullable=True),
        sa.Column(
            "image_enabled", sa.Boolean, nullable=False, server_default=sa.text("true")
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_products_sku", "products", ["sku"])

    # ── product_images ────────────────────────────────────────────────────────
    op.create_table(
        "product_images",
        sa.Column("image_id", sa.String(36), primary_key=True),
        sa.Column(
            "product_id",
            sa.String(36),
            sa.ForeignKey("products.product_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("image_url", sa.Text, nullable=False),
        sa.Column(
            "image_type",
            sa.Enum("custom", "default", name="image_type", create_type=False),
            nullable=False,
            server_default="custom",
        ),
        sa.Column(
            "image_enabled", sa.Boolean, nullable=False, server_default=sa.text("true")
        ),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_product_images_product_id", "product_images", ["product_id"])

    # ── sales ─────────────────────────────────────────────────────────────────
    op.create_table(
        "sales",
        sa.Column("sale_id", sa.String(36), primary_key=True),
        sa.Column(
            "sale_date",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("reference_no", sa.String(100), nullable=True),
        sa.Column("customer_name", sa.String(255), nullable=True),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column("total_amount", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column(
            "recorded_by",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("is_voided", sa.Boolean, nullable=False, server_default=sa.text("false")),
    )
    op.create_index("ix_sales_recorded_by", "sales", ["recorded_by"])
    op.create_index("ix_sales_sale_date", "sales", ["sale_date"])

    # ── sale_items ────────────────────────────────────────────────────────────
    op.create_table(
        "sale_items",
        sa.Column("line_id", sa.String(36), primary_key=True),
        sa.Column(
            "sale_id",
            sa.String(36),
            sa.ForeignKey("sales.sale_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "product_id",
            sa.String(36),
            sa.ForeignKey("products.product_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        sa.Column("unit_price", sa.Numeric(10, 2), nullable=False),
        sa.Column("line_total", sa.Numeric(12, 2), nullable=False),
    )
    op.create_index("ix_sale_items_sale_id", "sale_items", ["sale_id"])
    op.create_index("ix_sale_items_product_id", "sale_items", ["product_id"])

    # ── purchases ─────────────────────────────────────────────────────────────
    op.create_table(
        "purchases",
        sa.Column("purchase_id", sa.String(36), primary_key=True),
        sa.Column(
            "purchase_date",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("reference_no", sa.String(100), nullable=True),
        sa.Column("supplier_name", sa.String(255), nullable=False),
        sa.Column("supplier_contact", sa.String(255), nullable=True),
        sa.Column("total_cost", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column(
            "recorded_by",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_purchases_recorded_by", "purchases", ["recorded_by"])
    op.create_index("ix_purchases_purchase_date", "purchases", ["purchase_date"])

    # ── purchase_items ────────────────────────────────────────────────────────
    op.create_table(
        "purchase_items",
        sa.Column("line_id", sa.String(36), primary_key=True),
        sa.Column(
            "purchase_id",
            sa.String(36),
            sa.ForeignKey("purchases.purchase_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "product_id",
            sa.String(36),
            sa.ForeignKey("products.product_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        sa.Column("unit_cost", sa.Numeric(10, 2), nullable=False),
        sa.Column("line_total", sa.Numeric(12, 2), nullable=False),
        sa.Column("expiry_date", sa.Date, nullable=True),
    )
    op.create_index("ix_purchase_items_purchase_id", "purchase_items", ["purchase_id"])
    op.create_index("ix_purchase_items_product_id", "purchase_items", ["product_id"])

    # ── stock_movements ───────────────────────────────────────────────────────
    op.create_table(
        "stock_movements",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "product_id",
            sa.String(36),
            sa.ForeignKey("products.product_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "source_type",
            sa.Enum(
                "sale", "purchase", "manual_adjustment",
                name="stock_movement_source",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("source_id", sa.String(36), nullable=True),
        sa.Column("quantity_change", sa.Numeric(12, 3), nullable=False),
        sa.Column("resulting_balance", sa.Numeric(12, 3), nullable=False),
        sa.Column("reason", sa.Text, nullable=True),
        sa.Column(
            "recorded_by",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_stock_movements_product_id", "stock_movements", ["product_id"])
    op.create_index("ix_stock_movements_recorded_by", "stock_movements", ["recorded_by"])
    op.create_index("ix_stock_movements_created_at", "stock_movements", ["created_at"])


def downgrade() -> None:
    # Drop tables in reverse dependency order
    op.drop_table("stock_movements")
    op.drop_table("purchase_items")
    op.drop_table("purchases")
    op.drop_table("sale_items")
    op.drop_table("sales")
    op.drop_table("product_images")
    op.drop_table("products")
    op.drop_table("users")

    # Drop ENUM types
    sa.Enum(name="stock_movement_source").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="image_type").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="product_category").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="user_role").drop(op.get_bind(), checkfirst=True)
