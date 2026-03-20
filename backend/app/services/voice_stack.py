from __future__ import annotations

import hashlib
from io import BytesIO

import numpy as np

from app.config import Settings
from app.models.schemas import UserProfile, VoiceMatch

try:
    import soundfile as sf
except ImportError:  # pragma: no cover - optional dependency
    sf = None

try:
    from resemblyzer import VoiceEncoder, preprocess_wav
except ImportError:  # pragma: no cover - optional dependency
    VoiceEncoder = None
    preprocess_wav = None


class VoiceIdentifier:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._encoder = VoiceEncoder() if VoiceEncoder is not None else None

    def available(self) -> bool:
        return self._encoder is not None and sf is not None

    def extract_embedding(
        self,
        audio_bytes: bytes | None = None,
        voice_token: str | None = None,
    ) -> list[float]:
        if voice_token:
            return self._token_embedding(voice_token)
        if not audio_bytes or not self.available():
            return []
        try:
            wav, sample_rate = sf.read(BytesIO(audio_bytes), dtype="float32")
            if getattr(wav, "ndim", 1) > 1:
                wav = np.mean(wav, axis=1)
            processed = preprocess_wav(wav, sample_rate)
            return self._encoder.embed_utterance(processed).tolist()
        except Exception:
            return []

    def identify(
        self,
        audio_bytes: bytes | None,
        users: list[UserProfile],
        voice_token: str | None = None,
    ) -> VoiceMatch:
        embedding = self.extract_embedding(audio_bytes=audio_bytes, voice_token=voice_token)
        if not embedding or not users:
            return VoiceMatch(status="unknown", embedding=embedding)

        scored = sorted(
            (
                (self.score_profile(profile, embedding), profile)
                for profile in users
                if profile.voice_embedding or profile.voice_samples
            ),
            key=lambda item: item[0],
            reverse=True,
        )
        if not scored:
            return VoiceMatch(status="unknown", embedding=embedding)

        best_score, best_profile = scored[0]
        runner_up_score = scored[1][0] if len(scored) > 1 else -1.0
        margin = best_score - runner_up_score if runner_up_score >= 0 else 1.0

        status = "unknown"
        if best_score >= self.settings.speaker_known_threshold:
            status = "known"
            if runner_up_score >= self.settings.speaker_uncertain_threshold and margin < self.settings.speaker_margin_threshold:
                status = "uncertain"
        elif best_score >= self.settings.speaker_uncertain_threshold:
            status = "uncertain"

        return VoiceMatch(
            status=status,
            user_id=best_profile.user_id if status != "unknown" else None,
            user_name=best_profile.name if status != "unknown" else None,
            score=float(best_score),
            embedding=embedding,
        )

    def score_profile(self, profile: UserProfile, embedding: list[float]) -> float:
        scores: list[float] = []
        if profile.voice_embedding:
            scores.append(_cosine(profile.voice_embedding, embedding))
        sample_scores = [_cosine(sample, embedding) for sample in profile.voice_samples if sample]
        if sample_scores:
            sample_scores.sort(reverse=True)
            scores.append(sum(sample_scores[:3]) / min(3, len(sample_scores)))
            scores.append(sample_scores[0] * 0.98)
        return max(scores) if scores else -1.0

    def average_embeddings(self, embeddings: list[list[float]]) -> list[float]:
        valid = [np.array(item, dtype="float32") for item in embeddings if item]
        if not valid:
            return []
        mean = np.mean(valid, axis=0)
        norm = np.linalg.norm(mean)
        if norm == 0:
            return mean.tolist()
        return (mean / norm).tolist()

    def refresh_profile_samples(
        self,
        existing_samples: list[list[float]],
        new_embedding: list[float],
    ) -> list[list[float]]:
        if not new_embedding:
            return existing_samples
        samples = [sample for sample in existing_samples if sample]
        if any(_cosine(sample, new_embedding) > 0.995 for sample in samples):
            return samples
        samples.append(new_embedding)
        limit = self.settings.speaker_profile_sample_limit
        return samples[-limit:]

    def rebuild_voice_embedding(self, samples: list[list[float]]) -> list[float]:
        return self.average_embeddings(samples)

    def _token_embedding(self, token: str, size: int = 256) -> list[float]:
        seed = hashlib.sha256(token.encode("utf-8")).digest()
        values = []
        state = seed
        while len(values) < size:
            state = hashlib.sha256(state).digest()
            values.extend((byte / 255.0) * 2 - 1 for byte in state)
        vector = np.array(values[:size], dtype="float32")
        norm = np.linalg.norm(vector)
        return (vector / norm).tolist() if norm else vector.tolist()


def _cosine(left: list[float], right: list[float]) -> float:
    left_vector = np.array(left, dtype="float32")
    right_vector = np.array(right, dtype="float32")
    denom = np.linalg.norm(left_vector) * np.linalg.norm(right_vector)
    if denom == 0:
        return 0.0
    return float(np.dot(left_vector, right_vector) / denom)
