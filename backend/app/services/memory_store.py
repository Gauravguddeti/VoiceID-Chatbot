from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

import numpy as np

from app.config import Settings
from app.models.schemas import MemoryChunk

try:
    import chromadb
except ImportError:  # pragma: no cover - optional dependency
    chromadb = None

try:
    from sentence_transformers import SentenceTransformer
except ImportError:  # pragma: no cover - optional dependency
    SentenceTransformer = None


TOKEN_RE = re.compile(r"[a-zA-Z0-9']+")


class MemoryStore:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.settings.ensure_directories()
        self._fallback_dir = self.settings.data_dir / "memories"
        self._fallback_dir.mkdir(parents=True, exist_ok=True)
        self._client = (
            chromadb.PersistentClient(path=str(self.settings.chroma_dir))
            if chromadb is not None
            else None
        )
        self._embedder = (
            SentenceTransformer(self.settings.embedding_model)
            if SentenceTransformer is not None
            else None
        )

    def collection_name(self, user_id: str) -> str:
        return f"user_{user_id.replace('-', '_')}"

    def bootstrap_user_collection(self, user_id: str) -> None:
        if self._client is not None:
            self._client.get_or_create_collection(self.collection_name(user_id))
            return
        path = self._fallback_path(user_id)
        if not path.exists():
            path.write_text("[]", encoding="utf-8")

    def delete_user_collection(self, user_id: str) -> None:
        if self._client is not None:
            try:
                self._client.delete_collection(self.collection_name(user_id))
            except Exception:
                pass
            return
        self._fallback_path(user_id).unlink(missing_ok=True)

    def _collection(self, user_id: str):
        if self._client is None:
            return None
        return self._client.get_or_create_collection(self.collection_name(user_id))

    def _fallback_path(self, user_id: str) -> Path:
        return self._fallback_dir / f"{self.collection_name(user_id)}.json"

    def _fallback_read(self, user_id: str) -> list[MemoryChunk]:
        path = self._fallback_path(user_id)
        if not path.exists():
            return []
        payload = json.loads(path.read_text(encoding="utf-8") or "[]")
        return [MemoryChunk.model_validate(item) for item in payload]

    def _fallback_write(self, user_id: str, memories: list[MemoryChunk]) -> None:
        path = self._fallback_path(user_id)
        serialized = [memory.model_dump(mode="json") for memory in memories]
        path.write_text(json.dumps(serialized, indent=2), encoding="utf-8")

    def _embed_text(self, text: str) -> list[float] | None:
        if self._embedder is None:
            return None
        vector = self._embedder.encode(text, normalize_embeddings=True)
        return vector.tolist()

    def upsert_memory(self, chunk: MemoryChunk) -> MemoryChunk:
        collection = self._collection(chunk.user_id)
        if collection is None:
            memories = self._fallback_read(chunk.user_id)
            remaining = [item for item in memories if item.chunk_id != chunk.chunk_id]
            remaining.append(chunk)
            self._fallback_write(chunk.user_id, remaining)
            return chunk
        embeddings = None
        vector = self._embed_text(chunk.content)
        if vector is not None:
            embeddings = [vector]
        collection.upsert(
            ids=[chunk.chunk_id],
            documents=[chunk.content],
            metadatas=[
                {
                    "chunk_id": chunk.chunk_id,
                    "user_id": chunk.user_id,
                    "memory_type": chunk.memory_type,
                    "created_at": chunk.created_at.isoformat(),
                    "access_count": chunk.access_count,
                    "last_accessed": chunk.last_accessed.isoformat(),
                    **chunk.metadata,
                }
            ],
            embeddings=embeddings,
        )
        return chunk

    def list_memories(self, user_id: str) -> list[MemoryChunk]:
        collection = self._collection(user_id)
        if collection is None:
            memories = self._fallback_read(user_id)
            memories.sort(key=lambda item: item.created_at, reverse=True)
            return memories
        data = collection.get(include=["documents", "metadatas"])
        memories: list[MemoryChunk] = []
        for chunk_id, document, metadata in zip(
            data.get("ids", []),
            data.get("documents", []),
            data.get("metadatas", []),
        ):
            meta = dict(metadata or {})
            memories.append(
                MemoryChunk(
                    chunk_id=chunk_id,
                    user_id=user_id,
                    content=document or "",
                    memory_type=meta.pop("memory_type", "episodic"),
                    created_at=_parse_dt(meta.pop("created_at", None)),
                    access_count=int(meta.pop("access_count", 0)),
                    last_accessed=_parse_dt(meta.pop("last_accessed", None)),
                    metadata=meta,
                )
            )
        memories.sort(key=lambda item: item.created_at, reverse=True)
        return memories

    def query_memories(self, user_id: str, query: str, limit: int | None = None) -> list[MemoryChunk]:
        limit = limit or self.settings.memory_limit
        memories = self.list_memories(user_id)
        if not memories:
            return []

        query_vector = self._embed_text(query)
        query_tokens = _tokenize(query)
        scored: list[tuple[float, MemoryChunk]] = []
        for memory in memories:
            semantic_score = 0.0
            if query_vector is not None:
                memory_vector = self._embed_text(memory.content)
                if memory_vector is not None:
                    semantic_score = _cosine(query_vector, memory_vector)
            lexical_score = _lexical_overlap(query_tokens, _tokenize(memory.content))
            recency_score = _recency_boost(memory.last_accessed or memory.created_at)
            score = semantic_score * 0.65 + lexical_score * 0.2 + recency_score * 0.15
            scored.append((score, memory))

        ranked = [item for _, item in sorted(scored, key=lambda pair: pair[0], reverse=True)[:limit]]
        for memory in ranked:
            memory.access_count += 1
            memory.last_accessed = datetime.now(timezone.utc)
            self.upsert_memory(memory)
        return ranked

    def forget_memories(
        self,
        user_id: str,
        query: str | None = None,
        memory_type: str | None = None,
    ) -> list[str]:
        memories = self.list_memories(user_id)
        victims: list[str] = []
        survivors: list[MemoryChunk] = []
        query_tokens = _tokenize(query or "")
        for memory in memories:
            type_match = memory_type is None or memory.memory_type == memory_type
            query_match = not query_tokens or _lexical_overlap(query_tokens, _tokenize(memory.content)) > 0
            if type_match and query_match:
                victims.append(memory.chunk_id)
            else:
                survivors.append(memory)

        collection = self._collection(user_id)
        if collection is None:
            self._fallback_write(user_id, survivors)
        elif victims:
            collection.delete(ids=victims)
        return victims


def _tokenize(text: str) -> set[str]:
    return {token.lower() for token in TOKEN_RE.findall(text)}


def _lexical_overlap(left: Iterable[str], right: Iterable[str]) -> float:
    left_set = set(left)
    right_set = set(right)
    if not left_set or not right_set:
        return 0.0
    return len(left_set & right_set) / len(left_set | right_set)


def _recency_boost(ts: datetime) -> float:
    age_hours = max((datetime.now(timezone.utc) - ts).total_seconds() / 3600.0, 0.0)
    return 1.0 / (1.0 + math.log1p(age_hours + 1))


def _cosine(left: list[float], right: list[float]) -> float:
    left_vector = np.array(left)
    right_vector = np.array(right)
    denom = np.linalg.norm(left_vector) * np.linalg.norm(right_vector)
    if denom == 0:
        return 0.0
    return float(np.dot(left_vector, right_vector) / denom)


def _parse_dt(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    return datetime.fromisoformat(value)
