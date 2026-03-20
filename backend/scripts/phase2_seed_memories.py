from __future__ import annotations

from app.config import get_settings
from app.models.schemas import MemoryChunk, UserProfile
from app.services.memory_store import MemoryStore
from app.services.profile_store import ProfileStore


def main() -> None:
    settings = get_settings()
    profiles = ProfileStore(settings)
    memories = MemoryStore(settings)

    users = [
        UserProfile(
            user_id="gaurav-demo",
            name="Gaurav",
            voice_embedding=[],
            chroma_collection=memories.collection_name("gaurav-demo"),
            facts={"food_preference": "spicy food", "occupation": "computer science student"},
        ),
        UserProfile(
            user_id="arjun-demo",
            name="Arjun",
            voice_embedding=[],
            chroma_collection=memories.collection_name("arjun-demo"),
            facts={"food_preference": "pasta", "occupation": "designer"},
        ),
    ]

    for user in users:
        profiles.upsert_user(user)
        memories.bootstrap_user_collection(user.user_id)

    memories.upsert_memory(
        MemoryChunk(user_id="gaurav-demo", content="Gaurav asked about Bitcoin and likes spicy noodles.")
    )
    memories.upsert_memory(
        MemoryChunk(user_id="arjun-demo", content="Arjun was planning a UI redesign and likes Italian food.")
    )
    print("Seeded demo users and per-user memories.")


if __name__ == "__main__":
    main()
