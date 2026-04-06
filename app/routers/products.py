"""
Products router.

Endpoints (all prefixed /api/products in main.py):
    GET    /               — list products with filters + pagination
    GET    /{id}           — single product
    POST   /               — create product  (admin | manager)
    PUT    /{id}           — update product  (admin | manager)
    DELETE /{id}           — soft-delete     (admin only)
    POST   /{id}/image     — upload image    (admin | manager)
    PATCH  /{id}/image/toggle — toggle image visibility (admin | manager)

RBAC:
    admin   — full access
    staff   — read only (GET) + can record sales (handled in sales router)
    viewer  — read only
    manager — treated as "staff" with write access (per PRD, roles are admin/staff/viewer;
              if a future "manager" role is added it maps to admin writes)
"""
from __future__ import annotations

from datetime import date, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from supabase import Client

from app.core.auth import get_current_user, require_role
from app.core.supabase import get_supabase_client
from app.db.base import get_db
from app.db.models import Product, ProductImage
from app.schemas.product import (
    ImageToggleRequest,
    ImageUploadResponse,
    ProductCreate,
    ProductResponse,
    ProductUpdate,
)
from app.services.image import process_and_upload_image

router = APIRouter()

EXPIRY_SOON_DAYS = 30  # Products expiring within this many days are "expiring soon"


# ── helpers ───────────────────────────────────────────────────────────────────

def _product_to_response(p: Product) -> ProductResponse:
    return ProductResponse(
        product_id=p.product_id,
        name=p.name,
        sku=p.sku,
        category=p.category,
        sub_category=p.sub_category,
        unit=p.unit,
        cost_price=float(p.cost_price),
        selling_price=float(p.selling_price),
        stock_quantity=float(p.stock_quantity),
        min_stock_level=float(p.min_stock_level),
        expiry_date=p.expiry_date.isoformat() if p.expiry_date else None,
        is_active=p.is_active,
        image_url=p.image_url,
        image_enabled=p.image_enabled,
        created_at=p.created_at.astimezone(timezone.utc).isoformat(),
        updated_at=p.updated_at.astimezone(timezone.utc).isoformat(),
    )


# ── GET /products ─────────────────────────────────────────────────────────────

@router.get("/", response_model=dict)
async def list_products(
    search: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    sub_category: Optional[str] = Query(None),
    is_active: Optional[bool] = Query(None),
    low_stock: Optional[bool] = Query(None),
    expiring_soon: Optional[bool] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
) -> dict:
    """List products with optional filters and pagination."""
    stmt = select(Product)

    if is_active is not None:
        stmt = stmt.where(Product.is_active == is_active)
    else:
        stmt = stmt.where(Product.is_active == True)

    if category:
        stmt = stmt.where(Product.category == category)

    if sub_category:
        stmt = stmt.where(Product.sub_category == sub_category)

    if search:
        like = f"%{search}%"
        stmt = stmt.where(
            or_(
                Product.name.ilike(like),
                Product.sku.ilike(like),
            )
        )

    if low_stock:
        stmt = stmt.where(Product.stock_quantity <= Product.min_stock_level)

    if expiring_soon:
        today = date.today()
        from datetime import timedelta
        cutoff = today + timedelta(days=EXPIRY_SOON_DAYS)
        stmt = stmt.where(
            Product.expiry_date != None,
            Product.expiry_date <= cutoff,
        )

    # Count total
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total_result = await db.execute(count_stmt)
    total: int = total_result.scalar_one()

    # Paginate
    offset = (page - 1) * page_size
    stmt = stmt.order_by(Product.name).offset(offset).limit(page_size)
    result = await db.execute(stmt)
    products = result.scalars().all()

    return {
        "items": [_product_to_response(p) for p in products],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


# ── GET /products/next-sku ───────────────────────────────────────────────────
# NOTE: declared before /{product_id} so FastAPI matches it first.

@router.get("/next-sku", response_model=dict)
async def get_next_sku(
    category: str = Query(..., description="frozen_food or fish_product"),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
) -> dict:
    """
    Return the next available SKU for a given category.
    Format: FF-001 (frozen_food) / FP-001 (fish_product)
    """
    prefix = "FF" if category == "frozen_food" else "FP"
    like_pattern = f"{prefix}-%"
    result = await db.execute(
        select(Product.sku)
        .where(Product.sku.like(like_pattern))
        .order_by(Product.sku.desc())
        .limit(1)
    )
    last_sku = result.scalar_one_or_none()
    if last_sku:
        try:
            num = int(last_sku.split("-")[1]) + 1
        except (IndexError, ValueError):
            num = 1
    else:
        num = 1
    return {"sku": f"{prefix}-{num:03d}"}


# ── GET /products/default-images ─────────────────────────────────────────────
# NOTE: this route MUST be declared before /{product_id} so FastAPI matches it first.

@router.get("/default-images", response_model=List[dict])
async def list_default_images(
    current_user: dict = Depends(get_current_user),
) -> List[dict]:
    """
    Return a list of built-in default product images.

    Currently returns a hardcoded list of category-appropriate placeholder images.
    Can be extended to read from Supabase Storage or a seeded DB table.
    """
    defaults = [
        {"url": "/images/defaults/frozen-fish.webp",      "name": "Frozen Fish",      "category": "fish_product"},
        {"url": "/images/defaults/frozen-chicken.webp",   "name": "Frozen Chicken",   "category": "frozen_food"},
        {"url": "/images/defaults/frozen-beef.webp",      "name": "Frozen Beef",      "category": "frozen_food"},
        {"url": "/images/defaults/frozen-shrimp.webp",    "name": "Frozen Shrimp",    "category": "fish_product"},
        {"url": "/images/defaults/frozen-vegetables.webp","name": "Frozen Vegetables","category": "frozen_food"},
        {"url": "/images/defaults/frozen-squid.webp",     "name": "Frozen Squid",     "category": "fish_product"},
    ]
    return defaults


# ── GET /products/{id} ────────────────────────────────────────────────────────

@router.get("/{product_id}", response_model=ProductResponse)
async def get_product(
    product_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
) -> ProductResponse:
    product = await db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    return _product_to_response(product)


# ── POST /products ────────────────────────────────────────────────────────────

@router.post("/", response_model=ProductResponse, status_code=status.HTTP_201_CREATED)
async def create_product(
    payload: ProductCreate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_role("admin", "staff")),
) -> ProductResponse:
    """Create a new product. Requires admin or staff role."""
    # Check SKU uniqueness
    existing = await db.execute(select(Product).where(Product.sku == payload.sku))
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Product with SKU '{payload.sku}' already exists",
        )

    expiry: Optional[date] = None
    if payload.expiry_date:
        expiry = date.fromisoformat(payload.expiry_date)

    product = Product(
        name=payload.name,
        sku=payload.sku,
        category=payload.category,
        sub_category=payload.sub_category,
        unit=payload.unit,
        cost_price=payload.cost_price,
        selling_price=payload.selling_price,
        stock_quantity=payload.stock_quantity,
        min_stock_level=payload.min_stock_level,
        expiry_date=expiry,
        is_active=True,
        image_enabled=True,
    )
    db.add(product)
    await db.flush()
    await db.refresh(product)
    return _product_to_response(product)


# ── PUT /products/{id} ────────────────────────────────────────────────────────

@router.put("/{product_id}", response_model=ProductResponse)
async def update_product(
    product_id: str,
    payload: ProductUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_role("admin", "staff")),
) -> ProductResponse:
    """Update a product. Requires admin or staff role."""
    product = await db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")

    update_data = payload.model_dump(exclude_unset=True)

    # Handle expiry_date conversion
    if "expiry_date" in update_data:
        raw = update_data.pop("expiry_date")
        update_data["expiry_date"] = date.fromisoformat(raw) if raw else None

    for field, value in update_data.items():
        setattr(product, field, value)

    await db.flush()
    await db.refresh(product)
    return _product_to_response(product)


# ── DELETE /products/{id} ─────────────────────────────────────────────────────

@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_product(
    product_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_role("admin")),
) -> None:
    """Soft-delete (deactivate) a product. Requires admin role."""
    product = await db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")

    product.is_active = False
    await db.flush()


# ── POST /products/{id}/image ─────────────────────────────────────────────────

@router.post("/{product_id}/image", response_model=ImageUploadResponse)
async def upload_product_image(
    product_id: str,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_role("admin", "staff")),
    supabase: Client = Depends(get_supabase_client),
) -> ImageUploadResponse:
    """
    Upload an image for a product.

    Validates type (jpeg/png/webp), validates size (≤5 MB),
    resizes to 800×800 WebP with white padding, and uploads to Supabase Storage.
    """
    product = await db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")

    public_url = await process_and_upload_image(file, product_id, supabase)

    # Save image record
    image_record = ProductImage(
        product_id=product_id,
        image_url=public_url,
        image_type="custom",
        image_enabled=True,
    )
    db.add(image_record)

    # Update denormalized fields on product
    product.image_url = public_url
    product.image_enabled = True

    await db.flush()
    await db.refresh(image_record)

    return ImageUploadResponse(image_url=public_url, image_id=image_record.image_id)


# ── PATCH /products/{id}/image/toggle ────────────────────────────────────────

@router.patch("/{product_id}/image/toggle", status_code=status.HTTP_204_NO_CONTENT)
async def toggle_product_image(
    product_id: str,
    payload: ImageToggleRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_role("admin", "staff")),
) -> None:
    """Toggle whether a product's image is displayed."""
    product = await db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")

    product.image_enabled = payload.enabled
    await db.flush()
