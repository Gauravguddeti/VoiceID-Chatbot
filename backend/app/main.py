from __future__ import annotations

import base64
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.models.schemas import ForgetRequest
from app.services.assistant import VoiceAssistant


settings = get_settings()
assistant = VoiceAssistant(settings)


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.ensure_directories()
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health() -> dict[str, object]:
    return {
        "status": "ok",
        "voice_id_available": assistant.voice_identifier.available(),
        "whisper_available": assistant.speech_to_text.available(),
        "llm_provider": assistant.llm.provider_name(),
        "users": len(assistant.profile_store.list_users()),
    }


@app.get("/users")
async def list_users() -> list[dict[str, object]]:
    return assistant.users_payload()


@app.get("/users/{user_id}/memory")
async def list_user_memory(user_id: str) -> list[dict[str, object]]:
    if assistant.profile_store.get_user(user_id) is None:
        raise HTTPException(status_code=404, detail="User not found")
    return [memory.model_dump(mode="json") for memory in assistant.memory_store.list_memories(user_id)]


@app.delete("/users/{user_id}")
async def delete_user(user_id: str) -> dict[str, object]:
    if not assistant.profile_store.delete_user(user_id):
        raise HTTPException(status_code=404, detail="User not found")
    assistant.memory_store.delete_user_collection(user_id)
    assistant.conversation_store.clear(user_id)
    return {"deleted": True, "user_id": user_id}


@app.post("/users/{user_id}/forget")
async def forget_user_memories(user_id: str, payload: ForgetRequest) -> dict[str, object]:
    if assistant.profile_store.get_user(user_id) is None:
        raise HTTPException(status_code=404, detail="User not found")
    deleted = assistant.memory_store.forget_memories(user_id, payload.query, payload.memory_type)
    return {"deleted_ids": deleted, "count": len(deleted)}


@app.websocket("/ws/chat")
async def chat_socket(websocket: WebSocket) -> None:
    await websocket.accept()
    session_id = str(uuid4())
    assistant.get_or_create_session(session_id)
    await websocket.send_json({"type": "session", "sessionId": session_id})

    try:
        while True:
            message = await websocket.receive_json()
            message_type = message.get("type")

            if message_type == "ping":
                await websocket.send_json({"type": "pong"})
                continue

            if message_type == "audio_chunk":
                blob = base64.b64decode(message.get("data", ""))
                assistant.append_audio(session_id, blob, message.get("mimeType"))
                continue

            if message_type == "audio_turn":
                blob = base64.b64decode(message.get("data", ""))
                assistant.append_audio(session_id, blob, message.get("mimeType"))
                result = await assistant.process_audio_turn(session_id=session_id)
                await _emit_turn(websocket, result)
                continue

            if message_type == "text_turn":
                result = await assistant.process_text_turn(
                    session_id=session_id,
                    transcript=message.get("transcript", ""),
                    voice_token=message.get("voiceToken"),
                )
                await _emit_turn(websocket, result)
                continue

            if message_type == "end_utterance":
                result = await assistant.process_audio_turn(session_id=session_id)
                await _emit_turn(websocket, result)
                continue

            await websocket.send_json(
                {
                    "type": "error",
                    "message": f"Unsupported message type: {message_type}",
                }
            )
    except WebSocketDisconnect:
        assistant.close_session(session_id)


async def _emit_turn(websocket: WebSocket, result) -> None:
    await websocket.send_json({"type": "transcript", "text": result.transcript})
    await websocket.send_json(
        {
            "type": "speaker",
            "speaker": result.speaker.model_dump(mode="json"),
            "mode": result.mode,
        }
    )
    if result.user_profile is not None:
        await websocket.send_json(
            {
                "type": "profile",
                "profile": {
                    **result.user_profile.model_dump(mode="json"),
                    "memory_count": len(assistant.memory_store.list_memories(result.user_profile.user_id)),
                },
            }
        )
    await websocket.send_json(
        {
            "type": "assistant_message",
            "text": result.response,
            "mode": result.mode,
            "provider": result.provider,
            "memories": [memory.model_dump(mode="json") for memory in result.retrieved_memories],
            "onboardingPrompt": result.onboarding_prompt,
        }
    )
