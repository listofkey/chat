from __future__ import annotations

from fastapi import APIRouter, Request

from app.api.deps import CurrentUser, DBSession
from app.schemas.auth import LogoutRequest, RefreshTokenRequest, TokenPair, UserCreate, UserLogin, UserRead
from app.services.auth_service import login_user, logout_user, register_user, rotate_refresh_token

router = APIRouter()


@router.post("/register", response_model=TokenPair)
def register(payload: UserCreate, request: Request, db: DBSession):
    return register_user(db, request, payload)


@router.post("/login", response_model=TokenPair)
def login(payload: UserLogin, request: Request, db: DBSession):
    return login_user(db, request, payload.email, payload.password)


@router.post("/refresh", response_model=TokenPair)
def refresh(payload: RefreshTokenRequest, request: Request, db: DBSession):
    return rotate_refresh_token(db, request, payload.refresh_token)


@router.post("/logout")
def logout(payload: LogoutRequest, db: DBSession):
    logout_user(db, payload.refresh_token)
    return {"success": True}


@router.get("/me", response_model=UserRead)
def me(current_user: CurrentUser):
    return current_user
