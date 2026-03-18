from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.api.deps import CurrentUser, DBSession
from app.schemas.chat import ChatMessageRead, ChatSendRequest, ChatSessionCreate, ChatSessionRead, ChatSessionUpdate, UsageSummaryRead
from app.services.chat_service import (
    create_session,
    delete_session,
    get_session_or_404,
    get_usage_summary,
    list_messages,
    list_sessions,
    stream_chat_reply,
    stream_registry,
    update_session_title,
)

router = APIRouter()


@router.get("/sessions", response_model=list[ChatSessionRead])
def get_sessions(db: DBSession, current_user: CurrentUser):
    return list_sessions(db, current_user)


@router.post("/sessions", response_model=ChatSessionRead)
def post_session(payload: ChatSessionCreate, db: DBSession, current_user: CurrentUser):
    return create_session(db, current_user, payload.title)


@router.patch("/sessions/{session_id}", response_model=ChatSessionRead)
def patch_session(session_id: UUID, payload: ChatSessionUpdate, db: DBSession, current_user: CurrentUser):
    session = get_session_or_404(db, session_id, current_user)
    return update_session_title(db, session, payload.title)


@router.delete("/sessions/{session_id}")
def remove_session(session_id: UUID, db: DBSession, current_user: CurrentUser):
    session = get_session_or_404(db, session_id, current_user)
    delete_session(db, session)
    return {"success": True}


@router.get("/sessions/{session_id}/messages", response_model=list[ChatMessageRead])
def get_session_messages(session_id: UUID, db: DBSession, current_user: CurrentUser):
    get_session_or_404(db, session_id, current_user)
    return list_messages(db, session_id, current_user)


@router.post("/sessions/{session_id}/messages/stream")
async def stream_session_message(session_id: UUID, payload: ChatSendRequest, db: DBSession, current_user: CurrentUser):
    session = get_session_or_404(db, session_id, current_user)
    generator = stream_chat_reply(db, session, current_user, payload.content)
    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/sessions/{session_id}/stop")
def stop_session_message(session_id: UUID, db: DBSession, current_user: CurrentUser):
    get_session_or_404(db, session_id, current_user)
    return {"stopped": stream_registry.stop(session_id)}


@router.get("/usage/summary", response_model=UsageSummaryRead)
def usage_summary(db: DBSession, current_user: CurrentUser):
    return get_usage_summary(db, current_user)
