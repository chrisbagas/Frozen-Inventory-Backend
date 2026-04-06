"""
Tests for stock endpoints.

Covers:
    - POST /api/stock/adjust — successful positive adjustment
    - POST /api/stock/adjust — successful negative adjustment
    - POST /api/stock/adjust — adjustment that would go negative returns 422
    - POST /api/stock/adjust — non-existent product returns 404
    - POST /api/stock/adjust — creates StockMovement audit record
    - GET  /api/stock/movements — requires auth
"""
from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from fastapi import HTTPException
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Product, StockMovement, User
from app.routers.stock import adjust_stock
from app.schemas.stock import StockAdjustment


# ── Helpers ───────────────────────────────────────────────────────────────────

ADMIN_USER = {"id": "00000000-0000-0000-0000-000000000001", "email": "admin@test.com", "role": "admin"}


def _make_product(product_id: str | None = None, stock_quantity: Decimal = Decimal("100")) -> Product:
    p = Product()
    p.product_id = product_id or str(uuid.uuid4())
    p.name = "Frozen Tuna"
    p.sku = f"TUN-{(p.product_id)[:6]}"
    p.category = "fish_product"
    p.sub_category = None
    p.unit = "kg"
    p.cost_price = Decimal("8.00")
    p.selling_price = Decimal("15.00")
    p.stock_quantity = stock_quantity
    p.min_stock_level = Decimal("5")
    p.expiry_date = None
    p.is_active = True
    p.image_url = None
    p.image_enabled = True
    return p


async def _seed_user(db: AsyncSession) -> None:
    """Insert the ADMIN_USER into the DB to satisfy FK constraints."""
    user = User(
        id=ADMIN_USER["id"],
        email=ADMIN_USER["email"],
        name="Admin User",
        role="admin",
        is_active=True,
    )
    db.add(user)
    await db.flush()


# ── Auth tests ────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_movements_requires_auth(async_client: AsyncClient) -> None:
    """GET /stock/movements without token → 401."""
    response = await async_client.get("/api/stock/movements")
    assert response.status_code in (401, 403)


@pytest.mark.asyncio
async def test_adjust_stock_requires_auth(async_client: AsyncClient) -> None:
    """POST /stock/adjust without token → 401."""
    response = await async_client.post(
        "/api/stock/adjust",
        json={"product_id": str(uuid.uuid4()), "quantity_change": 10},
    )
    assert response.status_code in (401, 403)


# ── Business logic tests ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_positive_adjustment_increases_stock(db_session: AsyncSession) -> None:
    """A positive quantity_change should increase stock_quantity."""
    await _seed_user(db_session)

    product_id = str(uuid.uuid4())
    product = _make_product(product_id=product_id, stock_quantity=Decimal("50"))
    db_session.add(product)
    await db_session.flush()

    payload = StockAdjustment(product_id=product_id, quantity_change=Decimal("20"), reason="Stocktake correction")
    movement = await adjust_stock(payload, db=db_session, current_user=ADMIN_USER)

    assert movement.quantity_change == pytest.approx(20.0)
    assert movement.resulting_balance == pytest.approx(70.0)
    assert movement.source_type == "manual_adjustment"
    assert movement.reason == "Stocktake correction"

    # Verify the product row was updated
    result = await db_session.execute(select(Product).where(Product.product_id == product_id))
    updated = result.scalar_one()
    assert float(updated.stock_quantity) == pytest.approx(70.0)


@pytest.mark.asyncio
async def test_negative_adjustment_decreases_stock(db_session: AsyncSession) -> None:
    """A negative quantity_change should decrease stock_quantity."""
    await _seed_user(db_session)

    product_id = str(uuid.uuid4())
    product = _make_product(product_id=product_id, stock_quantity=Decimal("80"))
    db_session.add(product)
    await db_session.flush()

    payload = StockAdjustment(product_id=product_id, quantity_change=Decimal("-15"), reason="Wastage")
    movement = await adjust_stock(payload, db=db_session, current_user=ADMIN_USER)

    assert movement.quantity_change == pytest.approx(-15.0)
    assert movement.resulting_balance == pytest.approx(65.0)

    result = await db_session.execute(select(Product).where(Product.product_id == product_id))
    updated = result.scalar_one()
    assert float(updated.stock_quantity) == pytest.approx(65.0)


@pytest.mark.asyncio
async def test_adjustment_below_zero_returns_422(db_session: AsyncSession) -> None:
    """Adjustment resulting in negative stock should raise 422."""
    await _seed_user(db_session)

    product_id = str(uuid.uuid4())
    product = _make_product(product_id=product_id, stock_quantity=Decimal("10"))
    db_session.add(product)
    await db_session.flush()

    payload = StockAdjustment(product_id=product_id, quantity_change=Decimal("-50"), reason="Error")

    with pytest.raises(HTTPException) as exc_info:
        await adjust_stock(payload, db=db_session, current_user=ADMIN_USER)

    assert exc_info.value.status_code == 422
    assert "negative" in exc_info.value.detail.lower()


@pytest.mark.asyncio
async def test_adjustment_nonexistent_product_returns_404(db_session: AsyncSession) -> None:
    """Adjustment for a product_id that doesn't exist should raise 404."""
    await _seed_user(db_session)

    payload = StockAdjustment(
        product_id=str(uuid.uuid4()),
        quantity_change=Decimal("10"),
        reason="Test",
    )

    with pytest.raises(HTTPException) as exc_info:
        await adjust_stock(payload, db=db_session, current_user=ADMIN_USER)

    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_adjustment_creates_movement_audit_record(db_session: AsyncSession) -> None:
    """Every adjustment must create exactly one StockMovement record."""
    await _seed_user(db_session)

    product_id = str(uuid.uuid4())
    product = _make_product(product_id=product_id, stock_quantity=Decimal("100"))
    db_session.add(product)
    await db_session.flush()

    payload = StockAdjustment(product_id=product_id, quantity_change=Decimal("5"), reason="Audit test")
    await adjust_stock(payload, db=db_session, current_user=ADMIN_USER)

    result = await db_session.execute(
        select(StockMovement).where(StockMovement.product_id == product_id)
    )
    movements = result.scalars().all()
    assert len(movements) == 1
    assert movements[0].source_type == "manual_adjustment"
    assert movements[0].recorded_by == ADMIN_USER["id"]
    assert float(movements[0].quantity_change) == pytest.approx(5.0)
    assert float(movements[0].resulting_balance) == pytest.approx(105.0)
