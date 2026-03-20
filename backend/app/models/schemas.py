from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class MemoryChunk(BaseModel):
    chunk_id: str = Field(default_factory=lambda: str(uuid4()))
    user_id: str
    content: str
    memory_type: Literal["episodic", "semantic", "preference", "cache"] = "episodic"
    created_at: datetime = Field(default_factory=utc_now)
    access_count: int = 0
    last_accessed: datetime = Field(default_factory=utc_now)
    metadata: dict[str, Any] = Field(default_factory=dict)


class UserProfile(BaseModel):
    user_id: str = Field(default_factory=lambda: str(uuid4()))
    name: str
    voice_embedding: list[float] = Field(default_factory=list)
    voice_samples: list[list[float]] = Field(default_factory=list)
    chroma_collection: str
    created_at: datetime = Field(default_factory=utc_now)
    last_seen: datetime = Field(default_factory=utc_now)
    facts: dict[str, str] = Field(default_factory=dict)
    tone_preference: str = "casual"
    interaction_count: int = 0


class VoiceMatch(BaseModel):
    status: Literal["known", "uncertain", "unknown"] = "unknown"
    user_id: str | None = None
    user_name: str | None = None
    score: float = 0.0
    embedding: list[float] = Field(default_factory=list)


class ForgetRequest(BaseModel):
    query: str | None = None
    memory_type: Literal["episodic", "semantic", "preference", "cache"] | None = None


class ChatTurnResult(BaseModel):
    transcript: str
    speaker: VoiceMatch
    response: str
    mode: Literal["chat", "onboarding", "confirmation"] = "chat"
    user_profile: UserProfile | None = None
    retrieved_memories: list[MemoryChunk] = Field(default_factory=list)
    provider: str = "fallback"
    onboarding_prompt: str | None = None
