"""
Auth router — thin Supabase proxy.

Endpoints (all prefixed /api/auth in main.py):
    POST /login  — proxy to Supabase sign_in_with_password, return LoginResponse
    POST /logout — proxy to Supabase sign_out
    GET  /me     — return current user from JWT claims + DB lookup
"""
from __future__ import annotations

from datetime import timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from supabase import Client, AuthApiError

from app.core.auth import get_current_user
from app.core.supabase import get_supabase_client
from app.db.base import get_db
from app.db.models import User
from app.schemas.auth import LoginRequest, LoginResponse, RefreshRequest, UserResponse

router = APIRouter()


# ── POST /auth/login ──────────────────────────────────────────────────────────

@router.post("/login", response_model=LoginResponse, status_code=status.HTTP_200_OK)
async def login(
    credentials: LoginRequest,
    db: AsyncSession = Depends(get_db),
    supabase: Client = Depends(get_supabase_client),
) -> LoginResponse:
    """
    Authenticate via Supabase and return the access_token + user profile.

    The frontend stores the returned access_token in localStorage and attaches
    it as Authorization: Bearer {token} on all subsequent requests.
    """
    try:
        auth_response = supabase.auth.sign_in_with_password(
            {"email": credentials.email, "password": credentials.password}
        )
    except AuthApiError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if not auth_response.session or not auth_response.user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    sb_user = auth_response.user
    access_token = auth_response.session.access_token

    # Look up the user profile in our DB (may not exist yet — create on first login)
    sb_user_id = str(sb_user.id)
    result = await db.execute(select(User).where(User.id == sb_user_id))
    db_user = result.scalar_one_or_none()

    if db_user is None:
        # Auto-provision user on first login
        user_metadata = sb_user.user_metadata or {}
        role = user_metadata.get("role", "viewer")
        db_user = User(
            id=sb_user_id,
            email=sb_user.email or credentials.email,
            name=user_metadata.get("name", user_metadata.get("full_name", "")),
            role=role if role in ("admin", "staff", "viewer") else "viewer",
            is_active=True,
        )
        db.add(db_user)
        await db.flush()

    created_at_str = (
        db_user.created_at.astimezone(timezone.utc).isoformat()
        if db_user.created_at
        else ""
    )

    user_response = UserResponse(
        id=db_user.id,
        email=db_user.email,
        name=db_user.name,
        role=db_user.role,
        is_active=db_user.is_active,
        created_at=created_at_str,
    )

    return LoginResponse(
        access_token=access_token,
        refresh_token=auth_response.session.refresh_token or "",
        token_type="bearer",
        user=user_response,
    )


# ── POST /auth/logout ─────────────────────────────────────────────────────────

@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    current_user: dict = Depends(get_current_user),
    supabase: Client = Depends(get_supabase_client),
) -> None:
    """
    Sign out the current user server-side.

    The frontend removes the token from localStorage regardless of response.
    """
    try:
        supabase.auth.sign_out()
    except Exception:
        # Best-effort — frontend will clear the token anyway
        pass


# ── POST /auth/refresh ───────────────────────────────────────────────────────

@router.post("/refresh", response_model=LoginResponse)
async def refresh_token(
    payload: RefreshRequest,
    db: AsyncSession = Depends(get_db),
    supabase: Client = Depends(get_supabase_client),
) -> LoginResponse:
    """Exchange a refresh_token for a new access_token."""
    try:
        response = supabase.auth.refresh_session(payload.refresh_token)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        ) from exc

    if not response.session or not response.user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh failed")

    sb_user = response.user
    sb_user_id = str(sb_user.id)
    access_token = response.session.access_token
    new_refresh = response.session.refresh_token or ""

    result = await db.execute(select(User).where(User.id == sb_user_id))
    db_user = result.scalar_one_or_none()

    if db_user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    from datetime import timezone as _tz
    created_at_str = (
        db_user.created_at.astimezone(_tz.utc).isoformat() if db_user.created_at else ""
    )
    return LoginResponse(
        access_token=access_token,
        refresh_token=new_refresh,
        token_type="bearer",
        user=UserResponse(
            id=db_user.id,
            email=db_user.email,
            name=db_user.name,
            role=db_user.role,
            is_active=db_user.is_active,
            created_at=created_at_str,
        ),
    )


# ── GET /auth/me ──────────────────────────────────────────────────────────────

@router.get("/me", response_model=UserResponse)
async def get_me(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    """Return the profile of the currently authenticated user."""
    result = await db.execute(select(User).where(User.id == str(current_user["id"])))
    db_user = result.scalar_one_or_none()

    if db_user is None:
        # User exists in Supabase but not in our DB — return JWT-derived info
        return UserResponse(
            id=current_user["id"],
            email=current_user["email"],
            name="",
            role=current_user["role"],
            is_active=True,
            created_at="",
        )

    from datetime import timezone
    created_at_str = (
        db_user.created_at.astimezone(timezone.utc).isoformat()
        if db_user.created_at
        else ""
    )

    return UserResponse(
        id=db_user.id,
        email=db_user.email,
        name=db_user.name,
        role=db_user.role,
        is_active=db_user.is_active,
        created_at=created_at_str,
    )
