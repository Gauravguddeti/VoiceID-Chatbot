from __future__ import annotations

import tempfile
from pathlib import Path

from app.config import Settings

try:
    import whisper
except ImportError:  # pragma: no cover - optional dependency
    whisper = None


class SpeechToTextService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._model = None

    def available(self) -> bool:
        return whisper is not None

    def _load_model(self):
        if self._model is None and whisper is not None:
            self._model = whisper.load_model(self.settings.whisper_model)
        return self._model

    def transcribe(
        self,
        audio_bytes: bytes | None = None,
        transcript_override: str | None = None,
        mime_type: str | None = None,
    ) -> str:
        if transcript_override:
            return transcript_override.strip()
        if not audio_bytes or whisper is None:
            return ""

        suffix = _mime_suffix(mime_type)
        with tempfile.NamedTemporaryFile(
            dir=self.settings.temp_audio_dir,
            suffix=suffix,
            delete=False,
        ) as temp_file:
            temp_file.write(audio_bytes)
            temp_path = Path(temp_file.name)

        try:
            model = self._load_model()
            result = model.transcribe(
                str(temp_path),
                fp16=False,
                language=self.settings.whisper_language,
                task="transcribe",
                temperature=0.0,
                condition_on_previous_text=False,
                initial_prompt=self.settings.whisper_initial_prompt,
            )
            text = (result or {}).get("text", "").strip()
            return " ".join(text.split())
        except Exception:
            return ""
        finally:
            temp_path.unlink(missing_ok=True)


def _mime_suffix(mime_type: str | None) -> str:
    if not mime_type:
        return ".wav"
    if "webm" in mime_type:
        return ".webm"
    if "ogg" in mime_type:
        return ".ogg"
    if "mp4" in mime_type:
        return ".m4a"
    return ".wav"
