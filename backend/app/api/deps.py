from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db, set_current_user_context
from app.core.security import decode_token
from app.db.models import User


DBSession = Annotated[Session, Depends(get_db)]


def get_bearer_token(authorization: Annotated[str | None, Header()] = None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token")
    return authorization.split(" ", 1)[1].strip()


def get_current_user(db: DBSession, token: Annotated[str, Depends(get_bearer_token)]) -> User:
    credentials_error = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid access token")
    try:
        payload = decode_token(token)
    except Exception as exc:  # pragma: no cover - library specific
        raise credentials_error from exc

    if payload.get("type") != "access" or not payload.get("sub"):
        raise credentials_error

    user = db.query(User).filter(User.id == payload["sub"], User.is_active.is_(True)).first()
    if not user:
        raise credentials_error

    set_current_user_context(db, str(user.id))
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
