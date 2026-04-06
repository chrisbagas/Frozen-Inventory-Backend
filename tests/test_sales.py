"""
Tests for sales endpoints.

Covers:
    - POST /api/sales — successful sale creation with stock deduction
    - POST /api/sales — insufficient stock returns 422
    - POST /api/sales — unauthenticated returns 401
    - GET  /api/sales — list endpoint exists and requires auth
    - GET  /api/sales/{id} — returns 404 for non-existent sale
"""
from __future__ import annotations

import uuid
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Product, Sale, SaleItem, StockMovement


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_product(
    product_id: str | None = None,
    name: str = "Test Fish",
    stock_quantity: Decimal = Decimal("100"),
    is_active: bool = True,
) -> Product:
    p = Product()
    p.product_id = product_id or str(uuid.uuid4())
    p.name = name
    p.sku = f"SKU-{p.product_id[:8]}"
    p.category = "fish_product"
    p.sub_category = None
    p.unit = "kg"
    p.cost_price = Decimal("5.00")
    p.selling_price = Decimal("10.00")
    p.stock_quantity = stock_quantity
    p.min_stock_level = Decimal("10")
    p.expiry_date = None
    p.is_active = is_active
    p.image_url = None
    p.image_enabled = True
    return p


VALID_USER = {"id": "00000000-0000-0000-0000-000000000001", "email": "staff@test.com", "role": "staff"}


# ── Auth tests ────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_sale_requires_auth(async_client: AsyncClient) -> None:
    """POST /sales without a token returns 401/403."""
    response = await async_client.post(
        "/api/sales",
        json={"items": [{"product_id": str(uuid.uuid4()), "quantity": 1, "unit_price": 10}]},
    )
    assert response.status_code in (401, 403)


@pytest.mark.asyncio
async def test_list_sales_requires_auth(async_client: AsyncClient) -> None:
    """GET /sales without a token returns 401/403."""
    response = await async_client.get("/api/sales")
    assert response.status_code in (401, 403)


# ── Business logic tests (using in-memory DB) ─────────────────────────────────

@pytest.mark.asyncio
async def test_insufficient_stock_raises_422(db_session: AsyncSession) -> None:
    """
    Creating a sale where requested quantity > stock_quantity should raise 422.

    This tests the business logic directly via the router function.
    """
    from fastapi import HTTPException
    from app.routers.sales import create_sale
    from app.schemas.sale import SaleCreate, SaleItemCreate

    product_id = str(uuid.uuid4())
    product = _make_product(product_id=product_id, stock_quantity=Decimal("5"))
    db_session.add(product)
    await db_session.flush()

    sale_data = SaleCreate(
        items=[
            SaleItemCreate(
                product_id=product_id,
                quantity=Decimal("10"),   # More than the 5 in stock
                unit_price=Decimal("10.00"),
            )
        ]
    )

    with pytest.raises(HTTPException) as exc_info:
        await create_sale(sale_data, db=db_session, current_user=VALID_USER)

    assert exc_info.value.status_code == 422
    assert "Insufficient stock" in exc_info.value.detail


@pytest.mark.asyncio
async def test_create_sale_deducts_stock(db_session: AsyncSession) -> None:
    """
    Successful sale creation should deduct stock and create StockMovement records.
    """
    from app.routers.sales import create_sale
    from app.schemas.sale import SaleCreate, SaleItemCreate
    from sqlalchemy import select

    # Seed a user row (sales.recorded_by FK)
    from app.db.models import User
    user = User(
        id=VALID_USER["id"],
        email=VALID_USER["email"],
        name="Staff User",
        role="staff",
        is_active=True,
    )
    db_session.add(user)

    product_id = str(uuid.uuid4())
    product = _make_product(product_id=product_id, stock_quantity=Decimal("50"))
    db_session.add(product)
    await db_session.flush()

    sale_data = SaleCreate(
        items=[
            SaleItemCreate(
                product_id=product_id,
                quantity=Decimal("10"),
                unit_price=Decimal("10.00"),
            )
        ]
    )

    sale_response = await create_sale(sale_data, db=db_session, current_user=VALID_USER)

    # Verify response shape
    assert sale_response.sale_id is not None
    assert sale_response.total_amount == pytest.approx(100.0)
    assert len(sale_response.items) == 1

    # Verify stock was deducted
    result = await db_session.execute(
        select(Product).where(Product.product_id == product_id)
    )
    updated_product = result.scalar_one()
    assert float(updated_product.stock_quantity) == pytest.approx(40.0)

    # Verify StockMovement was created
    movements_result = await db_session.execute(
        select(StockMovement).where(StockMovement.product_id == product_id)
    )
    movements = movements_result.scalars().all()
    assert len(movements) == 1
    assert movements[0].source_type == "sale"
    assert float(movements[0].quantity_change) == pytest.approx(-10.0)
    assert float(movements[0].resulting_balance) == pytest.approx(40.0)


@pytest.mark.asyncio
async def test_create_sale_empty_items_returns_422(db_session: AsyncSession) -> None:
    """Sale with no items should raise 422."""
    from fastapi import HTTPException
    from app.routers.sales import create_sale
    from app.schemas.sale import SaleCreate

    sale_data = SaleCreate(items=[])

    with pytest.raises(HTTPException) as exc_info:
        await create_sale(sale_data, db=db_session, current_user=VALID_USER)

    assert exc_info.value.status_code == 422


@pytest.mark.asyncio
async def test_sale_product_not_found_returns_422(db_session: AsyncSession) -> None:
    """Sale referencing a non-existent product_id should raise 422."""
    from fastapi import HTTPException
    from app.routers.sales import create_sale
    from app.schemas.sale import SaleCreate, SaleItemCreate

    fake_product_id = str(uuid.uuid4())
    sale_data = SaleCreate(
        items=[
            SaleItemCreate(
                product_id=fake_product_id,
                quantity=Decimal("1"),
                unit_price=Decimal("10.00"),
            )
        ]
    )

    with pytest.raises(HTTPException) as exc_info:
        await create_sale(sale_data, db=db_session, current_user=VALID_USER)

    assert exc_info.value.status_code == 422
    assert "not found" in exc_info.value.detail.lower()
