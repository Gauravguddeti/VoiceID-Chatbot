from __future__ import annotations

import json
from datetime import datetime, timezone
from threading import RLock

from app.config import Settings
from app.models.schemas import UserProfile


class ProfileStore:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._lock = RLock()
        self.settings.ensure_directories()

    def _read_all(self) -> list[UserProfile]:
        with self._lock:
            raw = self.settings.profile_store.read_text(encoding="utf-8").strip() or "[]"
            payload = json.loads(raw)
        return [UserProfile.model_validate(item) for item in payload]

    def _write_all(self, users: list[UserProfile]) -> None:
        serialized = [user.model_dump(mode="json") for user in users]
        with self._lock:
            self.settings.profile_store.write_text(
                json.dumps(serialized, indent=2),
                encoding="utf-8",
            )

    def list_users(self) -> list[UserProfile]:
        return self._read_all()

    def get_user(self, user_id: str) -> UserProfile | None:
        for user in self._read_all():
            if user.user_id == user_id:
                return user
        return None

    def upsert_user(self, profile: UserProfile) -> UserProfile:
        users = self._read_all()
        replaced = False
        for index, current in enumerate(users):
            if current.user_id == profile.user_id:
                users[index] = profile
                replaced = True
                break
        if not replaced:
            users.append(profile)
        self._write_all(users)
        return profile

    def delete_user(self, user_id: str) -> bool:
        users = self._read_all()
        remaining = [user for user in users if user.user_id != user_id]
        deleted = len(remaining) != len(users)
        if deleted:
            self._write_all(remaining)
        return deleted

    def touch_user(self, user_id: str) -> UserProfile | None:
        user = self.get_user(user_id)
        if user is None:
            return None
        user.last_seen = datetime.now(timezone.utc)
        user.interaction_count += 1
        return self.upsert_user(user)
