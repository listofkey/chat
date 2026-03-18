from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import create_access_token, create_refresh_token, get_password_hash, hash_refresh_token, verify_password
from app.db.models import RefreshToken, User
from app.schemas.auth import TokenPair, UserCreate

settings = get_settings()


def _build_token_response(user: User, raw_refresh_token: str) -> TokenPair:
    access_token, access_token_expires_at = create_access_token(str(user.id))
    return TokenPair(
        access_token=access_token,
        refresh_token=raw_refresh_token,
        access_token_expires_at=access_token_expires_at,
        user=user,
    )


def _create_refresh_token_record(db: Session, user: User, request: Request) -> tuple[str, RefreshToken]:
    raw_refresh_token, token_hash = create_refresh_token()
    refresh_token = RefreshToken(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_expire_days),
        issued_ip=request.client.host if request.client else None,
        issued_user_agent=request.headers.get("user-agent"),
    )
    db.add(refresh_token)
    db.flush()
    return raw_refresh_token, refresh_token


def register_user(db: Session, request: Request, payload: UserCreate) -> TokenPair:
    existing_user = db.query(User).filter(User.email.ilike(payload.email)).first()
    if existing_user:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")

    user = User(
        email=payload.email.lower(),
        password_hash=get_password_hash(payload.password),
        display_name=payload.display_name or payload.email.split("@", 1)[0],
    )
    db.add(user)
    db.flush()

    raw_refresh_token, _ = _create_refresh_token_record(db, user, request)
    db.commit()
    return _build_token_response(user, raw_refresh_token)


def login_user(db: Session, request: Request, email: str, password: str) -> TokenPair:
    user = db.query(User).filter(User.email.ilike(email)).first()
    if not user or not verify_password(password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User is disabled")

    user.last_login_at = datetime.now(timezone.utc)
    raw_refresh_token, _ = _create_refresh_token_record(db, user, request)
    db.commit()
    return _build_token_response(user, raw_refresh_token)


def rotate_refresh_token(db: Session, request: Request, raw_refresh_token: str) -> TokenPair:
    token_hash = hash_refresh_token(raw_refresh_token)
    refresh_token = (
        db.query(RefreshToken)
        .join(User, User.id == RefreshToken.user_id)
        .filter(RefreshToken.token_hash == token_hash, RefreshToken.revoked_at.is_(None))
        .first()
    )
    if not refresh_token or refresh_token.expires_at <= datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired or invalid")

    user = db.query(User).filter(User.id == refresh_token.user_id, User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")

    new_raw_refresh_token, new_refresh_token = _create_refresh_token_record(db, user, request)
    refresh_token.revoked_at = datetime.now(timezone.utc)
    refresh_token.replaced_by_token_id = new_refresh_token.id
    db.commit()
    return _build_token_response(user, new_raw_refresh_token)


def logout_user(db: Session, raw_refresh_token: str) -> None:
    token_hash = hash_refresh_token(raw_refresh_token)
    refresh_token = db.query(RefreshToken).filter(RefreshToken.token_hash == token_hash).first()
    if refresh_token and refresh_token.revoked_at is None:
        refresh_token.revoked_at = datetime.now(timezone.utc)
        db.commit()
