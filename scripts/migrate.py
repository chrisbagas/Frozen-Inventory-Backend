"""
Direct SQL migration script for Supabase/pgBouncer environments.

Bypasses SQLAlchemy/Alembic DDL quirks with pgBouncer transaction mode.
Runs all DDL as raw SQL via asyncpg, then stamps alembic_version.

Usage (from backend/ directory):
    python scripts/migrate.py           # run migrations
    python scripts/migrate.py --reset   # drop all tables and re-migrate
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

import asyncpg


def get_dsn() -> str:
    url = os.environ["DATABASE_URL"]
    # asyncpg uses postgresql:// not postgresql+asyncpg://
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


RESET_SQL = """
DROP TABLE IF EXISTS stock_movements CASCADE;
DROP TABLE IF EXISTS purchase_items  CASCADE;
DROP TABLE IF EXISTS purchases       CASCADE;
DROP TABLE IF EXISTS sale_items      CASCADE;
DROP TABLE IF EXISTS sales           CASCADE;
DROP TABLE IF EXISTS product_images  CASCADE;
DROP TABLE IF EXISTS products        CASCADE;
DROP TABLE IF EXISTS users           CASCADE;
DROP TABLE IF EXISTS alembic_version CASCADE;
DROP TYPE IF EXISTS stock_movement_source CASCADE;
DROP TYPE IF EXISTS image_type            CASCADE;
DROP TYPE IF EXISTS product_category      CASCADE;
DROP TYPE IF EXISTS user_role             CASCADE;
"""

MIGRATE_SQL = """
-- ENUM types
CREATE TYPE user_role             AS ENUM ('admin', 'staff', 'viewer');
CREATE TYPE product_category      AS ENUM ('frozen_food', 'fish_product');
CREATE TYPE image_type            AS ENUM ('custom', 'default');
CREATE TYPE stock_movement_source AS ENUM ('sale', 'purchase', 'manual_adjustment');

-- users
CREATE TABLE users (
    id         TEXT        PRIMARY KEY,
    email      VARCHAR(255) NOT NULL UNIQUE,
    name       VARCHAR(255) NOT NULL DEFAULT '',
    role       user_role    NOT NULL DEFAULT 'staff',
    is_active  BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX ix_users_email ON users (email);

-- products
CREATE TABLE products (
    product_id      TEXT          PRIMARY KEY,
    name            VARCHAR(255)  NOT NULL,
    sku             VARCHAR(100)  NOT NULL UNIQUE,
    category        product_category NOT NULL,
    sub_category    VARCHAR(100),
    unit            VARCHAR(50)   NOT NULL,
    cost_price      NUMERIC(10,2) NOT NULL DEFAULT 0,
    selling_price   NUMERIC(10,2) NOT NULL DEFAULT 0,
    stock_quantity  NUMERIC(12,3) NOT NULL DEFAULT 0,
    min_stock_level NUMERIC(12,3) NOT NULL DEFAULT 0,
    expiry_date     DATE,
    is_active       BOOLEAN       NOT NULL DEFAULT TRUE,
    image_url       TEXT,
    image_enabled   BOOLEAN       NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ   NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ   NOT NULL DEFAULT now()
);
CREATE INDEX ix_products_sku ON products (sku);

-- product_images
CREATE TABLE product_images (
    image_id      TEXT        PRIMARY KEY,
    product_id    TEXT        NOT NULL REFERENCES products(product_id) ON DELETE CASCADE,
    image_url     TEXT        NOT NULL,
    image_type    image_type  NOT NULL DEFAULT 'custom',
    image_enabled BOOLEAN     NOT NULL DEFAULT TRUE,
    uploaded_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_product_images_product_id ON product_images (product_id);

-- sales
CREATE TABLE sales (
    sale_id       TEXT          PRIMARY KEY,
    sale_date     TIMESTAMPTZ   NOT NULL DEFAULT now(),
    reference_no  VARCHAR(100),
    customer_name VARCHAR(255),
    notes         TEXT,
    total_amount  NUMERIC(12,2) NOT NULL DEFAULT 0,
    recorded_by   TEXT          NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at    TIMESTAMPTZ   NOT NULL DEFAULT now(),
    is_voided     BOOLEAN       NOT NULL DEFAULT FALSE
);
CREATE INDEX ix_sales_recorded_by ON sales (recorded_by);
CREATE INDEX ix_sales_sale_date   ON sales (sale_date);

-- sale_items
CREATE TABLE sale_items (
    line_id    TEXT          PRIMARY KEY,
    sale_id    TEXT          NOT NULL REFERENCES sales(sale_id)     ON DELETE CASCADE,
    product_id TEXT          NOT NULL REFERENCES products(product_id) ON DELETE RESTRICT,
    quantity   NUMERIC(12,3) NOT NULL,
    unit_price NUMERIC(10,2) NOT NULL,
    line_total NUMERIC(12,2) NOT NULL
);
CREATE INDEX ix_sale_items_sale_id    ON sale_items (sale_id);
CREATE INDEX ix_sale_items_product_id ON sale_items (product_id);

-- purchases
CREATE TABLE purchases (
    purchase_id      TEXT          PRIMARY KEY,
    purchase_date    TIMESTAMPTZ   NOT NULL DEFAULT now(),
    reference_no     VARCHAR(100),
    supplier_name    VARCHAR(255)  NOT NULL,
    supplier_contact VARCHAR(255),
    total_cost       NUMERIC(12,2) NOT NULL DEFAULT 0,
    notes            TEXT,
    recorded_by      TEXT          NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at       TIMESTAMPTZ   NOT NULL DEFAULT now()
);
CREATE INDEX ix_purchases_recorded_by   ON purchases (recorded_by);
CREATE INDEX ix_purchases_purchase_date ON purchases (purchase_date);

-- purchase_items
CREATE TABLE purchase_items (
    line_id     TEXT          PRIMARY KEY,
    purchase_id TEXT          NOT NULL REFERENCES purchases(purchase_id) ON DELETE CASCADE,
    product_id  TEXT          NOT NULL REFERENCES products(product_id)   ON DELETE RESTRICT,
    quantity    NUMERIC(12,3) NOT NULL,
    unit_cost   NUMERIC(10,2) NOT NULL,
    line_total  NUMERIC(12,2) NOT NULL,
    expiry_date DATE
);
CREATE INDEX ix_purchase_items_purchase_id ON purchase_items (purchase_id);
CREATE INDEX ix_purchase_items_product_id  ON purchase_items (product_id);

-- stock_movements
CREATE TABLE stock_movements (
    id                TEXT                  PRIMARY KEY,
    product_id        TEXT                  NOT NULL REFERENCES products(product_id) ON DELETE RESTRICT,
    source_type       stock_movement_source NOT NULL,
    source_id         TEXT,
    quantity_change   NUMERIC(12,3)         NOT NULL,
    resulting_balance NUMERIC(12,3)         NOT NULL,
    reason            TEXT,
    recorded_by       TEXT                  NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at        TIMESTAMPTZ           NOT NULL DEFAULT now()
);
CREATE INDEX ix_stock_movements_product_id  ON stock_movements (product_id);
CREATE INDEX ix_stock_movements_recorded_by ON stock_movements (recorded_by);
CREATE INDEX ix_stock_movements_created_at  ON stock_movements (created_at);

-- alembic version stamp
CREATE TABLE IF NOT EXISTS alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);
INSERT INTO alembic_version (version_num) VALUES ('001');
"""


async def main(reset: bool) -> None:
    dsn = get_dsn()
    # statement_cache_size=0 required for pgBouncer transaction mode
    conn = await asyncpg.connect(dsn, statement_cache_size=0)
    try:
        if reset:
            print("Resetting database...")
            await conn.execute(RESET_SQL)
            print("Reset complete.")

        # Check if already migrated
        try:
            row = await conn.fetchrow("SELECT version_num FROM alembic_version")
            if row:
                print(f"Already at version {row['version_num']} — nothing to do.")
                print("Run with --reset to wipe and re-migrate.")
                return
        except asyncpg.UndefinedTableError:
            pass

        print("Running migration 001...")
        await conn.execute(MIGRATE_SQL)
        print("Migration complete. Database is at version 001.")

    finally:
        await conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true", help="Drop all tables and re-migrate")
    args = parser.parse_args()
    asyncio.run(main(args.reset))
