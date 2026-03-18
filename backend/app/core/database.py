from __future__ import annotations

from pathlib import Path

from sqlalchemy import text
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()

engine = create_engine(
    settings.database_url,
    future=True,
    pool_pre_ping=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def initialize_database() -> None:
    if not settings.auto_init_db:
        return

    sql_path = settings.sql_init_path
    if not sql_path.exists():
        return

    sql_script = Path(sql_path).read_text(encoding="utf-8")
    raw_connection = engine.raw_connection()
    try:
        cursor = raw_connection.cursor()
        cursor.execute(sql_script)
        raw_connection.commit()
    finally:
        raw_connection.close()


def set_current_user_context(db: Session, user_id: str) -> None:
    db.execute(
        text("SELECT set_config('app.current_user_id', :user_id, true)"),
        {"user_id": user_id},
    )
