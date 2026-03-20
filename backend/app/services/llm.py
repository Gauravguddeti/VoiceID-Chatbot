from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

import httpx

from app.config import Settings
from app.models.schemas import MemoryChunk, UserProfile

try:
    import yfinance as yf
except ImportError:  # pragma: no cover - optional dependency
    yf = None

try:
    from duckduckgo_search import DDGS
except ImportError:  # pragma: no cover - optional dependency
    DDGS = None


FACT_PATTERNS = {
    "name": re.compile(r"(?:my name is|i am|i'm|this is)\s+([A-Za-z][A-Za-z\s'-]{1,60})", re.IGNORECASE),
    "occupation": re.compile(r"(?:i am|i'm|i work as|i work at|i do)\s+(.+)", re.IGNORECASE),
    "food_preference": re.compile(r"(?:i like|i love|i'm into)\s+(.+)", re.IGNORECASE),
    "location": re.compile(r"(?:i study at|i work at|i'm at|i live in)\s+(.+)", re.IGNORECASE),
}
MEMORY_QUERY_HINTS = (
    "remember",
    "know about me",
    "what do i like",
    "my name",
    "my job",
    "my work",
    "my interests",
    "who am i",
)
LIVE_INFO_HINTS = ("latest", "today", "current", "news", "stock", "price", "market")
INDIAN_TITLES = {"mr", "mrs", "miss", "ms", "dr", "sir", "madam", "prof", "professor"}
STOPWORDS = {"my", "name", "i", "im", "this", "am"}


class LLMService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def provider_name(self) -> str:
        if self.settings.groq_api_key:
            return "groq"
        if self.settings.ollama_base_url:
            return "ollama"
        return "fallback"

    async def generate_response(
        self,
        profile: UserProfile,
        user_message: str,
        memories: list[MemoryChunk],
        recent_turns: list[dict[str, Any]] | None = None,
    ) -> tuple[str, str]:
        recent_turns = recent_turns or []
        guardrail = self._guardrail_response(profile, user_message, memories, recent_turns)
        if guardrail is not None:
            return self._post_process(user_message, guardrail), "guardrail"

        live_context = self._collect_live_context(user_message)
        if self._needs_live_data(user_message) and not live_context:
            return (
                "I don't have verified live information for that right now, so I don't want to guess. "
                "Please try again when live search is available or ask for general background instead.",
                "guardrail",
            )

        system_prompt = self._build_system_prompt(profile, memories, live_context, recent_turns)

        if self.settings.groq_api_key:
            response = await self._call_groq(system_prompt, user_message)
            if response:
                return self._post_process(user_message, response), "groq"

        response = await self._call_ollama(system_prompt, user_message)
        if response:
            return self._post_process(user_message, response), "ollama"

        fallback = self._fallback_response(profile, user_message, memories, live_context, recent_turns)
        return self._post_process(user_message, fallback), "fallback"

    async def summarize_turn(
        self,
        profile: UserProfile,
        user_message: str,
        assistant_message: str,
    ) -> str:
        summary = (
            f"{profile.name} asked: {user_message.strip()} "
            f"Assistant replied: {assistant_message.strip()}"
        )
        return summary[:700]

    async def extract_facts(
        self,
        question_key: str,
        answer: str,
        existing_facts: dict[str, str],
    ) -> dict[str, str]:
        updated = dict(existing_facts)
        cleaned = answer.strip()
        if not cleaned:
            return updated

        if question_key == "name":
            extracted_name = _extract_name(cleaned)
            if extracted_name:
                updated["name"] = extracted_name
            return updated

        if question_key == "occupation":
            updated["occupation"] = cleaned
            return updated

        if question_key == "food_preference":
            updated["food_preference"] = cleaned
            return updated

        if question_key == "location":
            updated["location"] = cleaned
            return updated

        if question_key == "free_topic":
            updated["recent_interest"] = cleaned
            return updated

        for fact_key, pattern in FACT_PATTERNS.items():
            match = pattern.search(cleaned)
            if match:
                updated[fact_key] = match.group(1).strip(" .")
        return updated

    def extract_explicit_memories(self, user_message: str, user_id: str) -> list[MemoryChunk]:
        findings: list[MemoryChunk] = []
        lowered = user_message.lower()
        now = datetime.now(timezone.utc)
        if any(token in lowered for token in ("i like", "i love", "my favorite", "i prefer")):
            findings.append(
                MemoryChunk(
                    user_id=user_id,
                    content=user_message,
                    memory_type="preference",
                    created_at=now,
                    last_accessed=now,
                )
            )
        if any(token in lowered for token in ("i work", "i study", "i live", "my name is", "i am from")):
            findings.append(
                MemoryChunk(
                    user_id=user_id,
                    content=user_message,
                    memory_type="semantic",
                    created_at=now,
                    last_accessed=now,
                )
            )
        return findings

    async def _call_groq(self, system_prompt: str, user_message: str) -> str:
        model = self.settings.groq_model or "llama-3.3-70b-versatile"
        url = "https://api.groq.com/openai/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.groq_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            "temperature": 0.2,
        }
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.post(url, headers=headers, json=payload)
                response.raise_for_status()
            data = response.json()
            return (
                data.get("choices", [{}])[0]
                .get("message", {})
                .get("content", "")
                .strip()
            )
        except Exception:
            return ""

    async def _call_ollama(self, system_prompt: str, user_message: str) -> str:
        if not self.settings.ollama_base_url:
            return ""
        url = f"{self.settings.ollama_base_url.rstrip('/')}/api/chat"
        payload = {
            "model": self.settings.ollama_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            "stream": False,
        }
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.post(url, json=payload)
                response.raise_for_status()
            data = response.json()
            return data.get("message", {}).get("content", "").strip()
        except Exception:
            return ""

    def _build_system_prompt(
        self,
        profile: UserProfile,
        memories: list[MemoryChunk],
        live_context: str,
        recent_turns: list[dict[str, Any]],
    ) -> str:
        memory_lines = "\n".join(f"- {memory.content}" for memory in memories) or "- No prior memory yet."
        recent_lines = "\n".join(
            f"- {turn.get('role', 'unknown')}: {turn.get('content', '')}"
            for turn in recent_turns[-self.settings.recent_conversation_limit :]
        ) or "- No recent conversation log."
        facts = str(profile.facts)
        return (
            "You are a friendly voice assistant with persistent per-user memory for Indian English conversations.\n"
            f"User name: {profile.name}\n"
            f"Tone preference: {profile.tone_preference}\n"
            f"Known facts: {facts}\n"
            f"Relevant memories:\n{memory_lines}\n"
            f"Recent conversation log:\n{recent_lines}\n"
            f"Live context:\n{live_context or '- None'}\n"
            "Rules:\n"
            "- Never invent user facts, preferences, names, locations, or history that are not grounded in Known facts, Relevant memories, or Recent conversation log.\n"
            "- If you are unsure, say you do not know yet.\n"
            "- For current events, prices, or news, only answer as current if Live context contains verified live information.\n"
            "- Be concise, natural, and conversational.\n"
            "- For health questions, include a short disclaimer that this is general information only."
        )

    def _fallback_response(
        self,
        profile: UserProfile,
        user_message: str,
        memories: list[MemoryChunk],
        live_context: str,
        recent_turns: list[dict[str, Any]],
    ) -> str:
        references = ", ".join(memory.content for memory in memories[:2]) or "no stored memories yet"
        recent = "; ".join(turn.get("content", "") for turn in recent_turns[-2:]) or "no recent conversation log"
        intro = f"{profile.name}, "
        if self._needs_live_data(user_message):
            intro += "I don't have verified live information for that right now, so I don't want to guess. "
        else:
            intro += "here's a grounded response based only on what I actually know so far. "
        return (
            f"{intro}You asked: '{user_message}'. "
            f"Relevant memory: {references}. "
            f"Recent conversation: {recent}. "
            f"{live_context}".strip()
        )

    def _collect_live_context(self, user_message: str) -> str:
        message = user_message.lower()
        snippets: list[str] = []

        if yf is not None and any(word in message for word in ("stock", "ticker", "price", "market")):
            ticker = _extract_ticker(user_message)
            if ticker:
                try:
                    info = yf.Ticker(ticker).fast_info
                    price = info.get("lastPrice")
                    if price:
                        snippets.append(f"Latest {ticker.upper()} price from yfinance: {price}.")
                except Exception:
                    snippets.append("Stock lookup was requested but live finance data was unavailable.")

        if DDGS is not None and any(word in message for word in ("news", "current", "today", "latest")):
            try:
                with DDGS() as ddgs:
                    results = list(ddgs.text(user_message, max_results=3))
                headlines = [item.get("title", "") for item in results if item.get("title")]
                if headlines:
                    snippets.append("Recent search headlines: " + "; ".join(headlines))
            except Exception:
                snippets.append("News search was requested but live web search was unavailable.")

        if any(word in message for word in ("health", "symptom", "medicine", "medical")):
            snippets.append("Health disclaimer: provide general information only, not medical advice.")

        return "\n".join(snippets)

    def _guardrail_response(
        self,
        profile: UserProfile,
        user_message: str,
        memories: list[MemoryChunk],
        recent_turns: list[dict[str, Any]],
    ) -> str | None:
        lowered = user_message.lower()
        if any(token in lowered for token in MEMORY_QUERY_HINTS):
            has_grounding = bool(profile.facts) or bool(memories) or bool(recent_turns)
            if not has_grounding:
                return "I don't know that about you yet. Tell me naturally and I'll remember it for later."
        return None

    def _needs_live_data(self, user_message: str) -> bool:
        lowered = user_message.lower()
        return any(token in lowered for token in LIVE_INFO_HINTS)

    def _post_process(self, user_message: str, response: str) -> str:
        if any(word in user_message.lower() for word in ("health", "symptom", "medicine", "medical")):
            disclaimer = " This is general information only and not a substitute for professional medical advice."
            if disclaimer.strip() not in response:
                response += disclaimer
        return response.strip()


def _extract_ticker(message: str) -> str | None:
    match = re.search(r"\b[A-Z]{1,5}\b", message)
    return match.group(0) if match else None


def _extract_name(answer: str) -> str | None:
    for pattern in (
        r"(?:my name is|i am|i'm|this is)\s+([A-Za-z][A-Za-z'.-]{1,30}(?:\s+[A-Za-z][A-Za-z'.-]{1,30}){0,2})",
        r"^([A-Za-z][A-Za-z'.-]{1,30}(?:\s+[A-Za-z][A-Za-z'.-]{1,30}){0,2})$",
    ):
        match = re.search(pattern, answer, re.IGNORECASE)
        if match:
            candidate = match.group(1).strip(" .,!?")
            tokens = [token for token in candidate.split() if token.lower().strip(".") not in INDIAN_TITLES]
            if not tokens:
                continue
            lowered = {token.lower() for token in tokens}
            if lowered & STOPWORDS:
                continue
            return " ".join(_smart_title(token) for token in tokens)
    return None


def _smart_title(token: str) -> str:
    if not token:
        return token
    return "-".join(part[:1].upper() + part[1:].lower() for part in token.split("-"))
