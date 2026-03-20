from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.models.schemas import MemoryChunk
from app.services.memory_store import MemoryStore


def make_settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        chroma_dir=tmp_path / "data" / "chroma",
        profile_store=tmp_path / "data" / "users.json",
        temp_audio_dir=tmp_path / "data" / "tmp_audio",
        ollama_base_url="",
    )


def test_memory_query_is_user_scoped(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    settings.ensure_directories()
    store = MemoryStore(settings)
    store.bootstrap_user_collection("user-a")
    store.bootstrap_user_collection("user-b")

    store.upsert_memory(MemoryChunk(user_id="user-a", content="Alice likes hiking in the Himalayas."))
    store.upsert_memory(MemoryChunk(user_id="user-b", content="Bob tracks Tesla stock every week."))

    results = store.query_memories("user-a", "Who likes hiking?")

    assert results
    assert all(item.user_id == "user-a" for item in results)
    assert "hiking" in results[0].content.lower()
