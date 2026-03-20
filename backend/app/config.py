from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_name: str = "VoiceID Chatbot Agent"
    host: str = "0.0.0.0"
    port: int = 8000
    frontend_origin: str = "http://localhost:5173"

    data_dir: Path = Field(default=REPO_ROOT / "data")
    chroma_dir: Path = Field(default=REPO_ROOT / "data" / "chroma")
    profile_store: Path = Field(default=REPO_ROOT / "data" / "users.json")
    temp_audio_dir: Path = Field(default=REPO_ROOT / "data" / "tmp_audio")
    conversations_dir: Path = Field(default=REPO_ROOT / "data" / "conversations")

    groq_api_key: str = ""
    groq_model: str = ""
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "mistral"

    whisper_model: str = "base"
    whisper_language: str = "en"
    whisper_initial_prompt: str = (
        "Indian English conversation. Common Indian names include Gaurav, Riya, Priya, Arjun, "
        "Neha, Siddharth, Kavya, Rahul, Aishwarya, Karan, Ananya, Harsh, Shreya, Nikhil, "
        "Aditya, Bengaluru, Hyderabad, Pune, Mumbai, Chennai, Kolkata, Delhi, Ahmedabad."
    )
    embedding_model: str = "all-MiniLM-L6-v2"

    speaker_known_threshold: float = 0.80
    speaker_uncertain_threshold: float = 0.55
    speaker_margin_threshold: float = 0.05
    speaker_sample_target: int = 4
    speaker_profile_sample_limit: int = 12
    memory_limit: int = 3
    recent_conversation_limit: int = 6

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    def ensure_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.chroma_dir.mkdir(parents=True, exist_ok=True)
        self.temp_audio_dir.mkdir(parents=True, exist_ok=True)
        self.conversations_dir.mkdir(parents=True, exist_ok=True)
        if not self.profile_store.exists():
            self.profile_store.write_text("[]", encoding="utf-8")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings
