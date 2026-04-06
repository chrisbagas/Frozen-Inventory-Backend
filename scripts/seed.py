"""
FrostTrack database seed script.

Inserts realistic dummy data for development/demo:
  - 3 users  (admin, staff x2)
  - 12 products (frozen food & fish)
  - 3 purchases spread over the last 30 days
  - 5 sales spread over the last 20 days
  - stock_movements auto-generated for every purchase and sale

Usage (from backend/ directory, venv active):
    python scripts/seed.py

    # Wipe existing data first:
    python scripts/seed.py --reset

IMPORTANT: The user `id` values below are seeded with fixed UUIDs.
These do NOT correspond to real Supabase Auth accounts.
To test the full auth flow, update ADMIN_ID / STAFF1_ID / STAFF2_ID
to match real user UUIDs from your Supabase Auth dashboard.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

# ── make sure app/ is importable ─────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings
from app.db.models import (
    Product,
    ProductImage,
    Purchase,
    PurchaseItem,
    Sale,
    SaleItem,
    StockMovement,
    User,
)

# ─────────────────────────────────────────────────────────────────────────────
# Fixed seed IDs — update ADMIN_ID to match your Supabase Auth user UUID
# ─────────────────────────────────────────────────────────────────────────────
ADMIN_ID  = "4caf49d3-752d-41b3-8488-ddf3750b8027"
STAFF1_ID = "00000000-0000-0000-0000-000000000002"
STAFF2_ID = "00000000-0000-0000-0000-000000000003"

NOW = datetime.now(timezone.utc)


def days_ago(n: int) -> datetime:
    return NOW - timedelta(days=n)


def future_date(days: int) -> date:
    return (NOW + timedelta(days=days)).date()


# ─────────────────────────────────────────────────────────────────────────────
# Seed data definitions
# ─────────────────────────────────────────────────────────────────────────────

USERS = [
    {"id": ADMIN_ID,  "email": "admin@frosttrack.com",  "name": "Admin User",    "role": "admin"},
    {"id": STAFF1_ID, "email": "budi@frosttrack.com",   "name": "Budi Santoso",  "role": "staff"},
    {"id": STAFF2_ID, "email": "sari@frosttrack.com",   "name": "Sari Dewi",     "role": "staff"},
]

# product_id → static UUID so purchases/sales can reference them
P = {k: str(uuid4()) for k in [
    "salmon", "shrimp", "tuna", "crab", "squid", "mackerel",
    "chicken_wings", "beef_patties", "spring_rolls", "mixed_veg", "dim_sum", "nuggets",
]}

PRODUCTS = [
    # ── Fish products ──────────────────────────────────────────────────────
    {
        "product_id": P["salmon"],
        "name": "Frozen Salmon Fillet",
        "sku": "FSH-001",
        "category": "fish_product",
        "sub_category": "Salmon",
        "unit": "kg",
        "cost_price": Decimal("85000"),
        "selling_price": Decimal("110000"),
        "stock_quantity": Decimal("0"),   # will be set by purchases
        "min_stock_level": Decimal("10"),
        "expiry_date": future_date(90),
    },
    {
        "product_id": P["shrimp"],
        "name": "Frozen Vannamei Shrimp",
        "sku": "FSH-002",
        "category": "fish_product",
        "sub_category": "Shrimp",
        "unit": "kg",
        "cost_price": Decimal("65000"),
        "selling_price": Decimal("85000"),
        "stock_quantity": Decimal("0"),
        "min_stock_level": Decimal("15"),
        "expiry_date": future_date(60),
    },
    {
        "product_id": P["tuna"],
        "name": "Frozen Tuna Loin",
        "sku": "FSH-003",
        "category": "fish_product",
        "sub_category": "Tuna",
        "unit": "kg",
        "cost_price": Decimal("90000"),
        "selling_price": Decimal("120000"),
        "stock_quantity": Decimal("0"),
        "min_stock_level": Decimal("8"),
        "expiry_date": future_date(120),
    },
    {
        "product_id": P["crab"],
        "name": "Frozen Snow Crab Legs",
        "sku": "FSH-004",
        "category": "fish_product",
        "sub_category": "Crab",
        "unit": "kg",
        "cost_price": Decimal("150000"),
        "selling_price": Decimal("195000"),
        "stock_quantity": Decimal("0"),
        "min_stock_level": Decimal("5"),
        "expiry_date": future_date(180),
    },
    {
        "product_id": P["squid"],
        "name": "Frozen Whole Squid",
        "sku": "FSH-005",
        "category": "fish_product",
        "sub_category": "Squid",
        "unit": "kg",
        "cost_price": Decimal("45000"),
        "selling_price": Decimal("62000"),
        "stock_quantity": Decimal("0"),
        "min_stock_level": Decimal("12"),
        "expiry_date": future_date(75),
    },
    {
        "product_id": P["mackerel"],
        "name": "Frozen Mackerel (Kembung)",
        "sku": "FSH-006",
        "category": "fish_product",
        "sub_category": "Mackerel",
        "unit": "kg",
        "cost_price": Decimal("28000"),
        "selling_price": Decimal("38000"),
        "stock_quantity": Decimal("0"),
        "min_stock_level": Decimal("20"),
        "expiry_date": future_date(45),  # expiring sooner — triggers alert
    },
    # ── Frozen food ────────────────────────────────────────────────────────
    {
        "product_id": P["chicken_wings"],
        "name": "Frozen Chicken Wings",
        "sku": "FRZ-001",
        "category": "frozen_food",
        "sub_category": "Poultry",
        "unit": "kg",
        "cost_price": Decimal("32000"),
        "selling_price": Decimal("45000"),
        "stock_quantity": Decimal("0"),
        "min_stock_level": Decimal("25"),
        "expiry_date": future_date(365),
    },
    {
        "product_id": P["beef_patties"],
        "name": "Frozen Beef Burger Patties",
        "sku": "FRZ-002",
        "category": "frozen_food",
        "sub_category": "Beef",
        "unit": "pcs",
        "cost_price": Decimal("8500"),
        "selling_price": Decimal("12000"),
        "stock_quantity": Decimal("0"),
        "min_stock_level": Decimal("50"),
        "expiry_date": future_date(270),
    },
    {
        "product_id": P["spring_rolls"],
        "name": "Frozen Spring Rolls (Lumpia)",
        "sku": "FRZ-003",
        "category": "frozen_food",
        "sub_category": "Snacks",
        "unit": "pcs",
        "cost_price": Decimal("3500"),
        "selling_price": Decimal("5000"),
        "stock_quantity": Decimal("0"),
        "min_stock_level": Decimal("100"),
        "expiry_date": future_date(180),
    },
    {
        "product_id": P["mixed_veg"],
        "name": "Frozen Mixed Vegetables",
        "sku": "FRZ-004",
        "category": "frozen_food",
        "sub_category": "Vegetables",
        "unit": "kg",
        "cost_price": Decimal("15000"),
        "selling_price": Decimal("22000"),
        "stock_quantity": Decimal("0"),
        "min_stock_level": Decimal("30"),
        "expiry_date": future_date(365),
    },
    {
        "product_id": P["dim_sum"],
        "name": "Frozen Dim Sum Assorted",
        "sku": "FRZ-005",
        "category": "frozen_food",
        "sub_category": "Dim Sum",
        "unit": "pack",
        "cost_price": Decimal("25000"),
        "selling_price": Decimal("35000"),
        "stock_quantity": Decimal("0"),
        "min_stock_level": Decimal("20"),
        "expiry_date": future_date(20),  # expiring very soon — triggers alert
    },
    {
        "product_id": P["nuggets"],
        "name": "Frozen Chicken Nuggets",
        "sku": "FRZ-006",
        "category": "frozen_food",
        "sub_category": "Poultry",
        "unit": "kg",
        "cost_price": Decimal("38000"),
        "selling_price": Decimal("52000"),
        "stock_quantity": Decimal("0"),
        "min_stock_level": Decimal("3"),   # low min_stock — will be stocked low to trigger alert
        "expiry_date": future_date(300),
    },
]

# ─────────────────────────────────────────────────────────────────────────────
# Purchases — build stock up first, then sell some off
# ─────────────────────────────────────────────────────────────────────────────
# stock_ledger tracks current balance per product for resulting_balance calc
stock_ledger: dict[str, Decimal] = {pid: Decimal("0") for pid in P.values()}


def make_purchase(
    purchase_date: datetime,
    supplier: str,
    reference: str,
    recorded_by: str,
    items: list[dict],  # {product_id, quantity, unit_cost, expiry_date?}
) -> tuple[dict, list[dict], list[dict]]:
    """Return (purchase_header, purchase_items, stock_movements)."""
    purchase_id = str(uuid4())
    total_cost = Decimal("0")
    p_items = []
    movements = []

    for item in items:
        pid = item["product_id"]
        qty = Decimal(str(item["quantity"]))
        unit_cost = item["unit_cost"]
        line_total = (qty * unit_cost).quantize(Decimal("0.01"))
        total_cost += line_total

        stock_ledger[pid] += qty
        balance = stock_ledger[pid]

        p_items.append({
            "line_id": str(uuid4()),
            "purchase_id": purchase_id,
            "product_id": pid,
            "quantity": qty,
            "unit_cost": unit_cost,
            "line_total": line_total,
            "expiry_date": item.get("expiry_date"),
        })
        movements.append({
            "id": str(uuid4()),
            "product_id": pid,
            "source_type": "purchase",
            "source_id": purchase_id,
            "quantity_change": qty,
            "resulting_balance": balance,
            "reason": f"Purchase from {supplier}",
            "recorded_by": recorded_by,
            "created_at": purchase_date,
        })

    header = {
        "purchase_id": purchase_id,
        "purchase_date": purchase_date,
        "reference_no": reference,
        "supplier_name": supplier,
        "supplier_contact": None,
        "total_cost": total_cost,
        "notes": None,
        "recorded_by": recorded_by,
        "created_at": purchase_date,
    }
    return header, p_items, movements


def make_sale(
    sale_date: datetime,
    reference: str,
    customer: str | None,
    recorded_by: str,
    items: list[dict],  # {product_id, quantity, unit_price}
) -> tuple[dict, list[dict], list[dict]]:
    """Return (sale_header, sale_items, stock_movements)."""
    sale_id = str(uuid4())
    total_amount = Decimal("0")
    s_items = []
    movements = []

    for item in items:
        pid = item["product_id"]
        qty = Decimal(str(item["quantity"]))
        unit_price = item["unit_price"]
        line_total = (qty * unit_price).quantize(Decimal("0.01"))
        total_amount += line_total

        stock_ledger[pid] -= qty
        balance = stock_ledger[pid]

        s_items.append({
            "line_id": str(uuid4()),
            "sale_id": sale_id,
            "product_id": pid,
            "quantity": qty,
            "unit_price": unit_price,
            "line_total": line_total,
        })
        movements.append({
            "id": str(uuid4()),
            "product_id": pid,
            "source_type": "sale",
            "source_id": sale_id,
            "quantity_change": -qty,
            "resulting_balance": balance,
            "reason": None,
            "recorded_by": recorded_by,
            "created_at": sale_date,
        })

    header = {
        "sale_id": sale_id,
        "sale_date": sale_date,
        "reference_no": reference,
        "customer_name": customer,
        "notes": None,
        "total_amount": total_amount,
        "recorded_by": recorded_by,
        "created_at": sale_date,
        "is_voided": False,
    }
    return header, s_items, movements


# ── Purchase 1 — 30 days ago (initial stocking) ───────────────────────────
pur1, pur1_items, pur1_movements = make_purchase(
    purchase_date=days_ago(30),
    supplier="PT Sumber Laut Segar",
    reference="PO-2026-001",
    recorded_by=ADMIN_ID,
    items=[
        {"product_id": P["salmon"],        "quantity": 50,  "unit_cost": Decimal("85000"), "expiry_date": future_date(90)},
        {"product_id": P["shrimp"],        "quantity": 80,  "unit_cost": Decimal("65000"), "expiry_date": future_date(60)},
        {"product_id": P["tuna"],          "quantity": 30,  "unit_cost": Decimal("90000"), "expiry_date": future_date(120)},
        {"product_id": P["squid"],         "quantity": 60,  "unit_cost": Decimal("45000"), "expiry_date": future_date(75)},
        {"product_id": P["mackerel"],      "quantity": 100, "unit_cost": Decimal("28000"), "expiry_date": future_date(45)},
    ],
)

pur2, pur2_items, pur2_movements = make_purchase(
    purchase_date=days_ago(30),
    supplier="CV Frozen Kingdom",
    reference="PO-2026-002",
    recorded_by=ADMIN_ID,
    items=[
        {"product_id": P["chicken_wings"], "quantity": 120, "unit_cost": Decimal("32000"), "expiry_date": future_date(365)},
        {"product_id": P["beef_patties"],  "quantity": 200, "unit_cost": Decimal("8500"),  "expiry_date": future_date(270)},
        {"product_id": P["spring_rolls"],  "quantity": 500, "unit_cost": Decimal("3500"),  "expiry_date": future_date(180)},
        {"product_id": P["mixed_veg"],     "quantity": 80,  "unit_cost": Decimal("15000"), "expiry_date": future_date(365)},
        {"product_id": P["dim_sum"],       "quantity": 60,  "unit_cost": Decimal("25000"), "expiry_date": future_date(20)},
        {"product_id": P["nuggets"],       "quantity": 5,   "unit_cost": Decimal("38000"), "expiry_date": future_date(300)},
    ],
)

# ── Purchase 2 — 15 days ago (restock fish) ───────────────────────────────
pur3, pur3_items, pur3_movements = make_purchase(
    purchase_date=days_ago(15),
    supplier="PT Sumber Laut Segar",
    reference="PO-2026-003",
    recorded_by=STAFF1_ID,
    items=[
        {"product_id": P["crab"],          "quantity": 20,  "unit_cost": Decimal("150000"), "expiry_date": future_date(180)},
        {"product_id": P["salmon"],        "quantity": 25,  "unit_cost": Decimal("85000"),  "expiry_date": future_date(90)},
        {"product_id": P["shrimp"],        "quantity": 40,  "unit_cost": Decimal("65000"),  "expiry_date": future_date(60)},
    ],
)

# ── Sales ──────────────────────────────────────────────────────────────────
sale1, sale1_items, sale1_movements = make_sale(
    sale_date=days_ago(20),
    reference="INV-2026-001",
    customer="Restoran Bintang Laut",
    recorded_by=STAFF1_ID,
    items=[
        {"product_id": P["salmon"],   "quantity": 5,  "unit_price": Decimal("110000")},
        {"product_id": P["shrimp"],   "quantity": 10, "unit_price": Decimal("85000")},
        {"product_id": P["tuna"],     "quantity": 3,  "unit_price": Decimal("120000")},
    ],
)

sale2, sale2_items, sale2_movements = make_sale(
    sale_date=days_ago(15),
    reference="INV-2026-002",
    customer="Hotel Samudra",
    recorded_by=STAFF2_ID,
    items=[
        {"product_id": P["crab"],          "quantity": 8,  "unit_price": Decimal("195000")},
        {"product_id": P["chicken_wings"], "quantity": 20, "unit_price": Decimal("45000")},
        {"product_id": P["spring_rolls"],  "quantity": 100, "unit_price": Decimal("5000")},
    ],
)

sale3, sale3_items, sale3_movements = make_sale(
    sale_date=days_ago(10),
    reference="INV-2026-003",
    customer="Warung Pak Budi",
    recorded_by=STAFF1_ID,
    items=[
        {"product_id": P["mackerel"],  "quantity": 15, "unit_price": Decimal("38000")},
        {"product_id": P["squid"],     "quantity": 8,  "unit_price": Decimal("62000")},
        {"product_id": P["mixed_veg"], "quantity": 10, "unit_price": Decimal("22000")},
    ],
)

sale4, sale4_items, sale4_movements = make_sale(
    sale_date=days_ago(5),
    reference="INV-2026-004",
    customer="Kafe Nelayan",
    recorded_by=STAFF2_ID,
    items=[
        {"product_id": P["beef_patties"], "quantity": 30, "unit_price": Decimal("12000")},
        {"product_id": P["dim_sum"],      "quantity": 15, "unit_price": Decimal("35000")},
        {"product_id": P["nuggets"],      "quantity": 2,  "unit_price": Decimal("52000")},
    ],
)

sale5, sale5_items, sale5_movements = make_sale(
    sale_date=days_ago(1),
    reference="INV-2026-005",
    customer=None,   # walk-in customer
    recorded_by=STAFF1_ID,
    items=[
        {"product_id": P["shrimp"],        "quantity": 5,  "unit_price": Decimal("85000")},
        {"product_id": P["chicken_wings"], "quantity": 10, "unit_price": Decimal("45000")},
    ],
)

ALL_PURCHASES     = [pur1,       pur2,       pur3]
ALL_PURCHASE_ITEMS = pur1_items + pur2_items + pur3_items
ALL_SALES         = [sale1,      sale2,      sale3,      sale4,      sale5]
ALL_SALE_ITEMS    = sale1_items + sale2_items + sale3_items + sale4_items + sale5_items
ALL_MOVEMENTS     = (
    pur1_movements + pur2_movements + pur3_movements
    + sale1_movements + sale2_movements + sale3_movements
    + sale4_movements + sale5_movements
)


# ─────────────────────────────────────────────────────────────────────────────
# Database helpers
# ─────────────────────────────────────────────────────────────────────────────

async def reset_tables(session: AsyncSession) -> None:
    """Delete all seed data in dependency order."""
    print("  Resetting tables...")
    for table in [
        "stock_movements", "sale_items", "sales",
        "purchase_items", "purchases",
        "product_images", "products", "users",
    ]:
        await session.execute(text(f"DELETE FROM {table}"))
    await session.commit()
    print("  Tables cleared.")


async def seed(session: AsyncSession) -> None:
    print("  Inserting users...")
    for u in USERS:
        session.add(User(**u))
    await session.flush()

    print("  Inserting products...")
    for p_data in PRODUCTS:
        session.add(Product(**p_data))
    await session.flush()

    print("  Inserting purchases...")
    for p in ALL_PURCHASES:
        session.add(Purchase(**p))
    await session.flush()

    for pi in ALL_PURCHASE_ITEMS:
        session.add(PurchaseItem(**pi))
    await session.flush()

    print("  Inserting sales...")
    for s in ALL_SALES:
        session.add(Sale(**s))
    await session.flush()

    for si in ALL_SALE_ITEMS:
        session.add(SaleItem(**si))
    await session.flush()

    print("  Inserting stock movements...")
    for m in ALL_MOVEMENTS:
        session.add(StockMovement(**m))
    await session.flush()

    # Update product stock_quantity to final ledger balances
    print("  Updating product stock quantities...")
    for product_data in PRODUCTS:
        pid = product_data["product_id"]
        final_qty = stock_ledger[pid]
        await session.execute(
            text("UPDATE products SET stock_quantity = :qty WHERE product_id = :pid"),
            {"qty": float(final_qty), "pid": pid},
        )

    await session.commit()


async def main(reset: bool) -> None:
    engine = create_async_engine(settings.DATABASE_URL, echo=False)
    AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)

    async with AsyncSessionLocal() as session:
        if reset:
            await reset_tables(session)
        print("Seeding database...")
        await seed(session)

    await engine.dispose()

    print("\nDone! Summary:")
    print(f"  Users:           {len(USERS)}")
    print(f"  Products:        {len(PRODUCTS)}")
    print(f"  Purchases:       {len(ALL_PURCHASES)}  ({len(ALL_PURCHASE_ITEMS)} line items)")
    print(f"  Sales:           {len(ALL_SALES)}  ({len(ALL_SALE_ITEMS)} line items)")
    print(f"  Stock movements: {len(ALL_MOVEMENTS)}")
    print()
    print("Final stock levels:")
    for prod in PRODUCTS:
        pid = prod["product_id"]
        print(f"  {prod['sku']}  {prod['name']:<35} {stock_ledger[pid]:>8} {prod['unit']}")
    print()
    print("NOTE: User IDs are placeholder UUIDs.")
    print("Update ADMIN_ID in this script to match your Supabase Auth user UUID")
    print("so that login works correctly.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed the FrostTrack database")
    parser.add_argument("--reset", action="store_true", help="Delete existing data before seeding")
    args = parser.parse_args()
    asyncio.run(main(args.reset))
