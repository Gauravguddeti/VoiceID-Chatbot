from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import Settings


class ConversationStore:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.settings.ensure_directories()
        self._dir = self.settings.conversations_dir

    def append_turn(
        self,
        user_id: str,
        role: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        if not content.strip():
            return
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "role": role,
            "content": content.strip(),
            "metadata": metadata or {},
        }
        with self._path(user_id).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=True) + "\n")

    def recent_turns(self, user_id: str, limit: int | None = None) -> list[dict[str, Any]]:
        path = self._path(user_id)
        if not path.exists():
            return []
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        limit = limit or self.settings.recent_conversation_limit
        return rows[-limit:]

    def clear(self, user_id: str) -> None:
        self._path(user_id).unlink(missing_ok=True)

    def _path(self, user_id: str) -> Path:
        return self._dir / f"{user_id}.jsonl"
