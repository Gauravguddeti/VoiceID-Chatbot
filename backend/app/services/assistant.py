from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.config import Settings
from app.models.schemas import ChatTurnResult, MemoryChunk, UserProfile, VoiceMatch
from app.services.conversation_store import ConversationStore
from app.services.llm import LLMService
from app.services.memory_store import MemoryStore
from app.services.profile_store import ProfileStore
from app.services.speech_to_text import SpeechToTextService
from app.services.voice_stack import VoiceIdentifier


ONBOARDING_FLOW = [
    ("name", "Hey, this voice sounds new! Mind telling me your name?"),
    ("occupation", "Nice to meet you {name}! What do you do?"),
    ("food_preference", "Interesting! What kind of food are you into?"),
    (
        "location",
        "Cool! Don't worry, I'm just learning your voice to recognize you later. Where do you study or work?",
    ),
    ("free_topic", "Awesome, got it! You're all set. What's on your mind?"),
]


@dataclass
class OnboardingState:
    step_index: int = 0
    answers: dict[str, str] = field(default_factory=dict)
    facts: dict[str, str] = field(default_factory=dict)
    embeddings: list[list[float]] = field(default_factory=list)

    @property
    def current_key(self) -> str:
        return ONBOARDING_FLOW[self.step_index][0]

    def current_prompt(self) -> str:
        prompt = ONBOARDING_FLOW[self.step_index][1]
        name = self.facts.get("name", "there")
        return prompt.format(name=name)


@dataclass
class SessionState:
    session_id: str
    audio_buffer: bytearray = field(default_factory=bytearray)
    mime_type: str | None = None
    pending_confirmation_user_id: str | None = None
    pending_confirmation_name: str | None = None
    onboarding: OnboardingState | None = None
    identified_user_id: str | None = None


class VoiceAssistant:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.profile_store = ProfileStore(settings)
        self.memory_store = MemoryStore(settings)
        self.conversation_store = ConversationStore(settings)
        self.voice_identifier = VoiceIdentifier(settings)
        self.speech_to_text = SpeechToTextService(settings)
        self.llm = LLMService(settings)
        self.sessions: dict[str, SessionState] = {}

    def get_or_create_session(self, session_id: str) -> SessionState:
        if session_id not in self.sessions:
            self.sessions[session_id] = SessionState(session_id=session_id)
        return self.sessions[session_id]

    def close_session(self, session_id: str) -> None:
        self.sessions.pop(session_id, None)

    def append_audio(self, session_id: str, audio_bytes: bytes, mime_type: str | None) -> None:
        session = self.get_or_create_session(session_id)
        session.audio_buffer.extend(audio_bytes)
        session.mime_type = mime_type or session.mime_type

    async def process_text_turn(
        self,
        session_id: str,
        transcript: str,
        voice_token: str | None = None,
    ) -> ChatTurnResult:
        return await self._handle_turn(
            session_id=session_id,
            audio_bytes=None,
            transcript_override=transcript,
            voice_token=voice_token,
            mime_type=None,
        )

    async def process_audio_turn(self, session_id: str) -> ChatTurnResult:
        session = self.get_or_create_session(session_id)
        audio_bytes = bytes(session.audio_buffer)
        mime_type = session.mime_type
        session.audio_buffer.clear()
        return await self._handle_turn(
            session_id=session_id,
            audio_bytes=audio_bytes,
            transcript_override=None,
            voice_token=None,
            mime_type=mime_type,
        )

    async def _handle_turn(
        self,
        session_id: str,
        audio_bytes: bytes | None,
        transcript_override: str | None,
        voice_token: str | None,
        mime_type: str | None,
    ) -> ChatTurnResult:
        session = self.get_or_create_session(session_id)
        transcript = self.speech_to_text.transcribe(
            audio_bytes=audio_bytes,
            transcript_override=transcript_override,
            mime_type=mime_type,
        )
        if not transcript:
            return ChatTurnResult(
                transcript="",
                speaker=VoiceMatch(status="unknown"),
                response="I heard audio, but I couldn't transcribe it yet. Install Whisper or use text mode for local validation.",
                mode="chat",
            )

        users = self.profile_store.list_users()
        voice_match = self.voice_identifier.identify(audio_bytes, users, voice_token=voice_token)
        current_embedding = voice_match.embedding

        if session.pending_confirmation_user_id:
            return await self._handle_confirmation(session, transcript, current_embedding)

        if session.onboarding is not None:
            return await self._handle_onboarding(session, transcript, current_embedding)

        if voice_match.status == "uncertain" and voice_match.user_id and voice_match.user_name:
            session.pending_confirmation_user_id = voice_match.user_id
            session.pending_confirmation_name = voice_match.user_name
            session.identified_user_id = voice_match.user_id
            return ChatTurnResult(
                transcript=transcript,
                speaker=voice_match,
                response=f"Hey, is that you {voice_match.user_name}?",
                mode="confirmation",
                onboarding_prompt="Please answer yes or no.",
            )

        if voice_match.status == "unknown":
            session.onboarding = OnboardingState()
            if current_embedding:
                session.onboarding.embeddings.append(current_embedding)
            prompt = session.onboarding.current_prompt()
            return ChatTurnResult(
                transcript=transcript,
                speaker=voice_match,
                response=prompt,
                mode="onboarding",
                onboarding_prompt=prompt,
            )

        session.identified_user_id = voice_match.user_id
        profile = self.profile_store.get_user(voice_match.user_id or "")
        if profile is None:
            return ChatTurnResult(
                transcript=transcript,
                speaker=VoiceMatch(status="unknown"),
                response="I recognized a voice profile, but the user record is missing. Please re-enroll this speaker.",
            )
        return await self._respond_as_known_user(profile, transcript, current_embedding, voice_match)

    async def _handle_confirmation(
        self,
        session: SessionState,
        transcript: str,
        current_embedding: list[float],
    ) -> ChatTurnResult:
        answer = transcript.strip().lower()
        if answer in {"yes", "yeah", "yep", "correct", "that's me", "it is"}:
            user_id = session.pending_confirmation_user_id or ""
            profile = self.profile_store.get_user(user_id)
            session.pending_confirmation_user_id = None
            session.pending_confirmation_name = None
            if profile is None:
                return ChatTurnResult(
                    transcript=transcript,
                    speaker=VoiceMatch(status="unknown"),
                    response="I couldn't recover that user profile. Let's onboard again.",
                )
            confirmed_speaker = VoiceMatch(
                status="known",
                user_id=profile.user_id,
                user_name=profile.name,
                score=max(self.settings.speaker_known_threshold, 0.7),
                embedding=current_embedding,
            )
            return await self._respond_as_known_user(profile, transcript, current_embedding, confirmed_speaker)

        session.pending_confirmation_user_id = None
        session.pending_confirmation_name = None
        session.onboarding = OnboardingState()
        if current_embedding:
            session.onboarding.embeddings.append(current_embedding)
        prompt = session.onboarding.current_prompt()
        return ChatTurnResult(
            transcript=transcript,
            speaker=VoiceMatch(status="unknown", embedding=current_embedding),
            response=prompt,
            mode="onboarding",
            onboarding_prompt=prompt,
        )

    async def _handle_onboarding(
        self,
        session: SessionState,
        transcript: str,
        current_embedding: list[float],
    ) -> ChatTurnResult:
        onboarding = session.onboarding
        assert onboarding is not None

        question_key = onboarding.current_key
        onboarding.answers[question_key] = transcript.strip()
        onboarding.facts = await self.llm.extract_facts(question_key, transcript, onboarding.facts)
        if current_embedding:
            onboarding.embeddings.append(current_embedding)

        if onboarding.step_index < len(ONBOARDING_FLOW) - 1:
            onboarding.step_index += 1
            prompt = onboarding.current_prompt()
            return ChatTurnResult(
                transcript=transcript,
                speaker=VoiceMatch(status="unknown", embedding=current_embedding),
                response=prompt,
                mode="onboarding",
                onboarding_prompt=prompt,
            )

        name = onboarding.facts.get("name") or onboarding.answers.get("name") or "New User"
        user_id = self._create_user_id(name)
        voice_samples = self._trim_samples(onboarding.embeddings)
        voice_embedding = self.voice_identifier.rebuild_voice_embedding(voice_samples)
        profile = UserProfile(
            user_id=user_id,
            name=name.title(),
            voice_embedding=voice_embedding,
            voice_samples=voice_samples,
            chroma_collection=self.memory_store.collection_name(user_id),
            facts={key: value for key, value in onboarding.facts.items() if key != "name"},
        )
        self.profile_store.upsert_user(profile)
        self.memory_store.bootstrap_user_collection(profile.user_id)
        self._store_onboarding_facts(profile)
        session.onboarding = None
        session.identified_user_id = profile.user_id

        topic = onboarding.answers.get("free_topic", transcript)
        recent_turns = self.conversation_store.recent_turns(profile.user_id)
        memories = self.memory_store.query_memories(profile.user_id, topic)
        response, provider = await self.llm.generate_response(profile, topic, memories, recent_turns)
        await self._persist_turn(profile, topic, response)
        return ChatTurnResult(
            transcript=transcript,
            speaker=VoiceMatch(status="known", user_id=profile.user_id, user_name=profile.name, score=1.0, embedding=voice_embedding),
            response=response,
            mode="chat",
            user_profile=profile,
            provider=provider,
        )

    async def _respond_as_known_user(
        self,
        profile: UserProfile,
        transcript: str,
        current_embedding: list[float],
        speaker: VoiceMatch,
    ) -> ChatTurnResult:
        updated_profile = profile
        if current_embedding and speaker.status == "known":
            updated_profile = self._merge_voice_sample(profile, current_embedding)

        recent_turns = self.conversation_store.recent_turns(updated_profile.user_id)
        memories = self.memory_store.query_memories(updated_profile.user_id, transcript)
        response, provider = await self.llm.generate_response(updated_profile, transcript, memories, recent_turns)
        touched_profile = self.profile_store.touch_user(updated_profile.user_id) or updated_profile

        await self._persist_turn(touched_profile, transcript, response)
        return ChatTurnResult(
            transcript=transcript,
            speaker=speaker,
            response=response,
            mode="chat",
            user_profile=touched_profile,
            retrieved_memories=memories,
            provider=provider,
        )

    async def _persist_turn(self, profile: UserProfile, transcript: str, response: str) -> None:
        self.conversation_store.append_turn(profile.user_id, "user", transcript)
        self.conversation_store.append_turn(profile.user_id, "assistant", response)
        summary = await self.llm.summarize_turn(profile, transcript, response)
        self.memory_store.upsert_memory(
            MemoryChunk(
                user_id=profile.user_id,
                content=summary,
                memory_type="episodic",
                metadata={"source": "turn_summary"},
            )
        )
        for memory in self.llm.extract_explicit_memories(transcript, profile.user_id):
            self.memory_store.upsert_memory(memory)

    def _store_onboarding_facts(self, profile: UserProfile) -> None:
        for key, value in profile.facts.items():
            self.memory_store.upsert_memory(
                MemoryChunk(
                    user_id=profile.user_id,
                    content=f"{profile.name} {key.replace('_', ' ')}: {value}",
                    memory_type="semantic",
                    metadata={"source": "onboarding"},
                )
            )

    def _merge_voice_sample(self, profile: UserProfile, embedding: list[float]) -> UserProfile:
        profile.voice_samples = self.voice_identifier.refresh_profile_samples(profile.voice_samples, embedding)
        profile.voice_embedding = self.voice_identifier.rebuild_voice_embedding(profile.voice_samples)
        self.profile_store.upsert_user(profile)
        return profile

    def _trim_samples(self, samples: list[list[float]]) -> list[list[float]]:
        valid = [sample for sample in samples if sample]
        return valid[-self.settings.speaker_profile_sample_limit :]

    def _create_user_id(self, name: str) -> str:
        normalized = "".join(ch for ch in name.lower() if ch.isalnum())[:12]
        suffix = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        return f"{normalized or 'user'}-{suffix}"

    def users_payload(self) -> list[dict[str, Any]]:
        users = self.profile_store.list_users()
        payload: list[dict[str, Any]] = []
        for user in users:
            payload.append(
                {
                    **user.model_dump(mode="json"),
                    "memory_count": len(self.memory_store.list_memories(user.user_id)),
                }
            )
        return payload
