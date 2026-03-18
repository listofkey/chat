from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ChatSessionCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class ChatSessionUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class ChatSessionRead(BaseModel):
    id: UUID
    title: str
    context_summary: str | None
    summary_covered_until_sequence: int
    status: str
    last_message_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ChatMessageRead(BaseModel):
    id: UUID
    session_id: UUID
    sequence_number: int
    role: str
    status: str
    content: str
    provider: str | None
    model_name: str | None
    finish_reason: str | None
    prompt_tokens: int
    completion_tokens: int
    error_message: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ChatSendRequest(BaseModel):
    content: str = Field(min_length=1, max_length=12000)


class UsageSummaryRead(BaseModel):
    input_tokens: int
    output_tokens: int
    total_requests: int

