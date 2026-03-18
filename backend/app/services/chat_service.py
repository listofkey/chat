from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from time import perf_counter
from uuid import UUID

from fastapi import HTTPException, status
from langchain_core.messages import BaseMessage
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import ChatMessage, ChatSession, UsageRecord, User
from app.schemas.chat import UsageSummaryRead
from app.services.llm_service import build_langchain_messages, estimate_tokens, llm_service
from app.services.session_cache import session_cache

settings = get_settings()

SYSTEM_PROMPT = "你是一个个人知识问答助手。请严格围绕用户问题回答，优先结合当前会话上下文，使用清晰、直接、可执行的中文输出。"


class StreamRegistry:
    def __init__(self) -> None:
        self._events: dict[str, asyncio.Event] = {}

    def start(self, session_id: UUID) -> asyncio.Event:
        key = str(session_id)
        existing = self._events.get(key)
        if existing and not existing.is_set():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This session is already generating")

        event = asyncio.Event()
        self._events[key] = event
        return event

    def stop(self, session_id: UUID) -> bool:
        event = self._events.get(str(session_id))
        if not event:
            return False
        event.set()
        return True

    def clear(self, session_id: UUID, event: asyncio.Event) -> None:
        key = str(session_id)
        if self._events.get(key) is event:
            self._events.pop(key, None)


stream_registry = StreamRegistry()


def _session_query(db: Session, user: User):
    return db.query(ChatSession).filter(ChatSession.user_id == user.id)


def _message_query(db: Session, session_id: UUID, user: User):
    return (
        db.query(ChatMessage)
        .filter(ChatMessage.user_id == user.id, ChatMessage.session_id == session_id)
        .order_by(ChatMessage.sequence_number.asc())
    )


def get_session_or_404(db: Session, session_id: UUID, user: User) -> ChatSession:
    session = _session_query(db, user).filter(ChatSession.id == session_id).first()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    return session


def list_sessions(db: Session, user: User) -> list[ChatSession]:
    return _session_query(db, user).order_by(ChatSession.updated_at.desc()).all()


def create_session(db: Session, user: User, title: str | None = None) -> ChatSession:
    session = ChatSession(
        user_id=user.id,
        title=(title or "New Chat").strip() or "New Chat",
        status="active",
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def update_session_title(db: Session, session: ChatSession, title: str) -> ChatSession:
    session.title = title.strip()
    db.commit()
    db.refresh(session)
    return session


def delete_session(db: Session, session: ChatSession) -> None:
    session_cache.invalidate(session.id)
    db.delete(session)
    db.commit()


def list_messages(db: Session, session_id: UUID, user: User) -> list[ChatMessage]:
    return _message_query(db, session_id, user).all()


def _next_sequence(db: Session, session_id: UUID, user: User) -> int:
    current = (
        db.query(func.max(ChatMessage.sequence_number))
        .filter(ChatMessage.session_id == session_id, ChatMessage.user_id == user.id)
        .scalar()
    )
    return int(current or 0) + 1


def create_user_message(db: Session, session: ChatSession, user: User, content: str) -> ChatMessage:
    message = ChatMessage(
        session_id=session.id,
        user_id=user.id,
        sequence_number=_next_sequence(db, session.id, user),
        role="user",
        status="completed",
        content=content.strip(),
    )
    db.add(message)
    db.flush()
    return message


def create_assistant_placeholder(db: Session, session: ChatSession, user: User) -> ChatMessage:
    message = ChatMessage(
        session_id=session.id,
        user_id=user.id,
        sequence_number=_next_sequence(db, session.id, user),
        role="assistant",
        status="streaming",
        content="",
    )
    db.add(message)
    db.flush()
    return message


def maybe_update_default_title(session: ChatSession, latest_question: str) -> None:
    if session.title != "New Chat":
        return

    normalized = " ".join(latest_question.split())
    session.title = normalized[:28] + ("..." if len(normalized) > 28 else "")


def refresh_session_summary(db: Session, session: ChatSession, user: User) -> None:
    messages = list_messages(db, session.id, user)
    completed = [item for item in messages if item.status in {"completed", "stopped"}]
    if len(completed) <= settings.summary_trigger_messages:
        return

    retained = completed[-settings.context_message_window :]
    covered_until = retained[0].sequence_number - 1 if retained else 0
    older = [item for item in completed if item.sequence_number <= covered_until]
    if not older:
        return

    summary_lines = []
    for item in older[-8:]:
        role_name = "用户" if item.role == "user" else "助手"
        summary_lines.append(f"{role_name}: {item.content[:160]}")

    session.context_summary = "\n".join(summary_lines)[:4000]
    session.summary_covered_until_sequence = covered_until
    session.summary_updated_at = datetime.now(timezone.utc)


def _serialize_message(message: ChatMessage) -> dict[str, str]:
    return {
        "role": message.role,
        "content": message.content,
        "status": message.status,
    }


def _get_recent_history(db: Session, session: ChatSession, user: User) -> list[dict[str, str]]:
    cached = session_cache.get_recent_messages(session.id)
    if cached and cached.get("covered_until") == session.summary_covered_until_sequence:
        return cached.get("messages", [])

    messages = (
        db.query(ChatMessage)
        .filter(
            ChatMessage.user_id == user.id,
            ChatMessage.session_id == session.id,
            ChatMessage.sequence_number > session.summary_covered_until_sequence,
            ChatMessage.status.in_(("completed", "stopped")),
        )
        .order_by(ChatMessage.sequence_number.asc())
        .all()
    )
    recent = [_serialize_message(item) for item in messages[-settings.context_message_window :]]
    session_cache.set_recent_messages(
        session.id,
        {
            "covered_until": session.summary_covered_until_sequence,
            "messages": recent,
        },
    )
    return recent


def build_prompt_messages(
    db: Session,
    session: ChatSession,
    user: User,
) -> tuple[list[BaseMessage], list[dict[str, str]]]:
    history = _get_recent_history(db, session, user)
    return build_langchain_messages(SYSTEM_PROMPT, session.context_summary, history), history


def record_usage(
    db: Session,
    *,
    user: User,
    session: ChatSession,
    message: ChatMessage,
    provider: str,
    model_name: str,
    request_status: str,
    input_tokens: int,
    output_tokens: int,
    latency_ms: int,
) -> None:
    db.add(
        UsageRecord(
            user_id=user.id,
            session_id=session.id,
            message_id=message.id,
            provider=provider,
            model_name=model_name,
            operation_type="chat",
            request_status=request_status,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
        )
    )


def get_usage_summary(db: Session, user: User) -> UsageSummaryRead:
    input_tokens, output_tokens, total_requests = (
        db.query(
            func.coalesce(func.sum(UsageRecord.input_tokens), 0),
            func.coalesce(func.sum(UsageRecord.output_tokens), 0),
            func.count(UsageRecord.id),
        )
        .filter(UsageRecord.user_id == user.id)
        .one()
    )
    return UsageSummaryRead(
        input_tokens=int(input_tokens or 0),
        output_tokens=int(output_tokens or 0),
        total_requests=int(total_requests or 0),
    )


def sse_event(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


async def stream_chat_reply(db: Session, session: ChatSession, user: User, question: str):
    start = perf_counter()
    cancel_event = stream_registry.start(session.id)
    user_message = create_user_message(db, session, user, question)
    assistant_message = create_assistant_placeholder(db, session, user)
    maybe_update_default_title(session, question)
    refresh_session_summary(db, session, user)
    prompt_messages, history = build_prompt_messages(db, session, user)
    input_tokens = estimate_tokens("\n".join(item["content"] for item in history))
    meta = {"provider": "mock", "model_name": "local-fallback", "usage": {}}
    chunks: list[str] = []

    db.flush()
    yield sse_event("assistant_message", {"assistant_message_id": str(assistant_message.id)})

    try:
        async for event in llm_service.stream_chat(prompt_messages, history, cancel_event):
            if event["type"] == "delta":
                chunks.append(event["text"])
                assistant_message.content = "".join(chunks)
                yield sse_event("delta", {"content": event["text"]})
            elif event["type"] == "meta":
                meta = event

        final_text = "".join(chunks).strip()
        output_tokens = meta["usage"].get("output_tokens") or estimate_tokens(final_text)
        input_tokens = meta["usage"].get("input_tokens") or input_tokens
        assistant_message.provider = meta["provider"]
        assistant_message.model_name = meta["model_name"]
        assistant_message.prompt_tokens = input_tokens
        assistant_message.completion_tokens = output_tokens
        assistant_message.finish_reason = "stopped" if cancel_event.is_set() else "stop"
        assistant_message.status = "stopped" if cancel_event.is_set() else "completed"
        assistant_message.content = final_text
        session_cache.invalidate(session.id)
        refresh_session_summary(db, session, user)
        record_usage(
            db,
            user=user,
            session=session,
            message=assistant_message,
            provider=meta["provider"],
            model_name=meta["model_name"],
            request_status="aborted" if cancel_event.is_set() else "success",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=int((perf_counter() - start) * 1000),
        )
        usage_summary = get_usage_summary(db, user)
        db.commit()
        yield sse_event(
            "done",
            {
                "message": {
                    "id": str(assistant_message.id),
                    "session_id": str(assistant_message.session_id),
                    "sequence_number": assistant_message.sequence_number,
                    "role": assistant_message.role,
                    "status": assistant_message.status,
                    "content": assistant_message.content,
                    "provider": assistant_message.provider,
                    "model_name": assistant_message.model_name,
                    "finish_reason": assistant_message.finish_reason,
                    "prompt_tokens": assistant_message.prompt_tokens,
                    "completion_tokens": assistant_message.completion_tokens,
                    "error_message": assistant_message.error_message,
                    "created_at": assistant_message.created_at.isoformat(),
                    "updated_at": assistant_message.updated_at.isoformat(),
                },
                "session": {
                    "id": str(session.id),
                    "title": session.title,
                    "context_summary": session.context_summary,
                    "summary_covered_until_sequence": session.summary_covered_until_sequence,
                    "status": session.status,
                    "last_message_at": session.last_message_at.isoformat() if session.last_message_at else None,
                    "created_at": session.created_at.isoformat(),
                    "updated_at": session.updated_at.isoformat(),
                },
                "usage_summary": usage_summary.model_dump(),
                "user_message_id": str(user_message.id),
            },
        )
    except Exception as exc:
        assistant_message.status = "error"
        assistant_message.error_message = str(exc)
        assistant_message.finish_reason = "error"
        assistant_message.provider = meta["provider"]
        assistant_message.model_name = meta["model_name"]
        session_cache.invalidate(session.id)
        record_usage(
            db,
            user=user,
            session=session,
            message=assistant_message,
            provider=meta["provider"],
            model_name=meta["model_name"],
            request_status="error",
            input_tokens=input_tokens,
            output_tokens=0,
            latency_ms=int((perf_counter() - start) * 1000),
        )
        db.commit()
        yield sse_event("error", {"message": str(exc)})
    finally:
        stream_registry.clear(session.id, cancel_event)
