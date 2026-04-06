"""
FrostTrack FastAPI application entry point.

Run with:
    uvicorn app.main:app --reload
"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings

# ── App factory ───────────────────────────────────────────────────────────────

app = FastAPI(
    title="FrostTrack API",
    description="Frozen Foods & Fish Inventory Management System",
    version="1.0.0",
    docs_url="/docs" if settings.is_development else None,
    redoc_url="/redoc" if settings.is_development else None,
    openapi_url="/openapi.json" if settings.is_development else None,
)

# ── CORS ─────────────────────────────────────────────────────────────────────

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ───────────────────────────────────────────────────────────────────

from app.routers import auth, products, sales, purchases, stock, dashboard  # noqa: E402

app.include_router(auth.router,       prefix="/api/auth",       tags=["auth"])
app.include_router(products.router,   prefix="/api/products",   tags=["products"])
app.include_router(sales.router,      prefix="/api/sales",      tags=["sales"])
app.include_router(purchases.router,  prefix="/api/purchases",  tags=["purchases"])
app.include_router(stock.router,      prefix="/api/stock",      tags=["stock"])
app.include_router(dashboard.router,  prefix="/api/dashboard",  tags=["dashboard"])


# ── Health check ──────────────────────────────────────────────────────────────

@app.get("/health", tags=["system"])
async def health_check() -> dict:
    """Simple liveness probe — returns 200 OK with status."""
    return {"status": "ok"}


@app.get("/", tags=["system"])
async def root() -> dict:
    """Root redirect information."""
    return {
        "service": "FrostTrack API",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/health",
    }
