"""
Supabase JWT authentication middleware and RBAC helpers.

Usage
-----
# Require any authenticated user
@router.get("/protected")
async def protected(user: dict = Depends(get_current_user)):
    return {"user_id": user["id"]}

# Require specific roles
@router.delete("/products/{product_id}")
async def delete_product(
    product_id: str,
    user: dict = Depends(require_role("admin")),
):
    ...
"""
from __future__ import annotations

from typing import Any

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from supabase import Client

from app.core.supabase import get_supabase_client
from app.db.base import get_db

security = HTTPBearer(auto_error=True)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    supabase: Client = Depends(get_supabase_client),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Verify the Supabase Bearer JWT by calling supabase.auth.get_user().
    Role is resolved from the local DB users table (not Supabase metadata)
    so that role changes in DB take effect without re-issuing tokens.

    Returns: {id, email, role}
    Raises 401 if the token is missing, malformed, or expired.
    """
    token = credentials.credentials
    try:
        response = supabase.auth.get_user(token)
        user = response.user
        if user is None:
            raise ValueError("No user returned")
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user_id = str(user.id)

    # Resolve role from DB (authoritative) — fall back to user_metadata then "viewer"
    from app.db.models import User  # local import to avoid circular
    result = await db.execute(select(User.role).where(User.id == user_id))
    db_role = result.scalar_one_or_none()

    if db_role is not None:
        role = db_role
    else:
        user_metadata: dict = user.user_metadata or {}
        role = user_metadata.get("role") or "viewer"

    return {
        "id": user_id,
        "email": user.email or "",
        "role": role,
    }


def require_role(*roles: str):
    """
    FastAPI dependency factory that restricts access to users with one of the
    given roles.

    Example:
        @router.post("/products")
        async def create_product(user: dict = Depends(require_role("admin", "staff"))):
            ...
    """

    async def _dependency(
        current_user: dict = Depends(get_current_user),
    ) -> dict:
        if current_user["role"] not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Access denied. Required role(s): {', '.join(roles)}. "
                    f"Your role: {current_user['role']}"
                ),
            )
        return current_user

    return _dependency
