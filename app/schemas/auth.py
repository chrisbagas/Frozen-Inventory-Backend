"""
Auth schemas — match frontend/src/types/auth.ts exactly.

TypeScript shapes:
    User            → id, email, name, role, is_active, created_at
    LoginRequest    → email, password
    LoginResponse   → access_token, token_type, user
"""
from __future__ import annotations

from pydantic import BaseModel, EmailStr


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserResponse(BaseModel):
    id: str
    email: str
    name: str
    role: str          # "admin" | "staff" | "viewer"
    is_active: bool
    created_at: str    # ISO 8601

    model_config = {"from_attributes": True}


class LoginResponse(BaseModel):
    access_token: str
    refresh_token: str = ""
    token_type: str = "bearer"
    user: UserResponse


class RefreshRequest(BaseModel):
    refresh_token: str
