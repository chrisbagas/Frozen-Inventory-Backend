"""
Supabase client singleton for use in auth proxy and storage operations.

Usage (as a FastAPI dependency):
    from app.core.supabase import get_supabase_client
    ...
    supabase: Client = Depends(get_supabase_client)
"""
from __future__ import annotations

from functools import lru_cache

from supabase import Client, create_client

from app.core.config import settings


@lru_cache(maxsize=1)
def _create_supabase_client() -> Client:
    """Create and cache a Supabase service-role client."""
    return create_client(
        supabase_url=settings.SUPABASE_URL,
        supabase_key=settings.SUPABASE_SERVICE_ROLE_KEY,
    )


def get_supabase_client() -> Client:
    """FastAPI dependency that returns the cached Supabase client."""
    return _create_supabase_client()
