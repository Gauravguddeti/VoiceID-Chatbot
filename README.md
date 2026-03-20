# VoiceID Chatbot Agent

A local-first voice assistant built with React and FastAPI. It identifies who is speaking, onboard new users through conversation, stores per-user memory, and uses that memory before generating each reply.

The product follows the PRD in [VoiceID_Chatbot_PRD.md](./VoiceID_Chatbot_PRD.md), but the codebase has now moved past a bare scaffold: voice ID, onboarding, persistent memory, Groq integration, Whisper transcription, and the browser app are all wired together.

## What The System Does

- Listens to microphone audio from the React frontend.
- Transcribes the utterance with Whisper.
- Extracts a speaker embedding with Resemblyzer.
- Matches that embedding against saved voice profiles.
- If the speaker is known, loads that user's memory and recent conversation.
- If the speaker is new, runs a conversational onboarding flow while collecting voice samples.
- Sends user context plus retrieved memory into the LLM.
- Stores the new turn back into persistent memory.

## How Voice Identification Works

Voice identification lives mainly in [voice_stack.py](./backend/app/services/voice_stack.py).

### Stored Voice Profile Per User

Each user profile stores:

- `voice_embedding`: a centroid embedding built from the user's saved samples
- `voice_samples`: multiple historical speaker embeddings, not just one
- profile metadata like name, facts, timestamps, and interaction count

This matters because one single embedding is usually too brittle. The same person can sound different depending on pitch, pace, energy, mic distance, background noise, and mood.

### Matching Logic

For every new utterance:

1. Audio is converted into a speaker embedding.
2. The system scores that embedding against every saved user profile.
3. A profile score is computed using both:
   - cosine similarity to the profile centroid
   - cosine similarity to the strongest saved sample embeddings
4. Profiles are ranked by score.
5. The final result is classified as:
   - `known` if the best score is above the known threshold
   - `uncertain` if the score is in the ambiguous zone or the best match is too close to the runner-up
   - `unknown` if no strong match exists

### Why This Helps In Real Use

This is the key logic that reduces false new-user detection for the same speaker:

- onboarding stores multiple samples instead of one
- known users keep adding fresh samples over time
- the system compares against both the centroid and the sample bank
- similar voices are pushed into confirmation instead of being blindly accepted

### Current Thresholds

Configured in [config.py](./backend/app/config.py):

- `speaker_known_threshold = 0.80`
- `speaker_uncertain_threshold = 0.55`
- `speaker_margin_threshold = 0.05`

That last margin is important for multi-user handling: even if one user is the top match, the result can still be marked uncertain when the second-best voice is too close.

## How New User Onboarding Works

The onboarding flow lives in [assistant.py](./backend/app/services/assistant.py).

When a voice is unknown, the assistant does not ask for a technical enrollment step. Instead it starts a natural conversation:

1. asks the user's name
2. asks what they do
3. asks their food preference
4. asks where they study or work
5. asks an open-ended final prompt

While this happens, the backend is also:

- collecting voice embeddings from each response
- extracting structured facts
- creating the user profile
- creating the user's memory space

After onboarding finishes, the next utterance from that same voice should be recognized immediately.

## How Memory And RAG Work

Memory is not tied to the WebSocket session. It persists on disk.

### Persistent Stores

- User profiles: [data/users.json](./data/users.json)
- Conversation logs: [data/conversations](./data/conversations)
- Vector / memory store: Chroma under [data/chroma](./data/chroma) when available
- JSON memory fallback: [data/memories](./data/memories) when Chroma is not available

### Memory Types

The system stores several forms of memory:

- `semantic`: stable facts about the user
- `preference`: likes, dislikes, favorites, tone cues
- `episodic`: summaries of conversation turns
- `cache`: reserved for query/result caching

### Retrieval Flow

For a known user message:

1. the system loads recent saved conversation turns for that user
2. it queries that user's memory collection for relevant chunks
3. retrieval uses semantic similarity plus a recency boost
4. top memories are injected into the prompt
5. the assistant replies using that grounded context
6. the new turn is written back to memory and conversation logs

This means the assistant can remember:

- name
- work / study info
- food preference
- explicit interests
- recent conversation topics
- prior facts that were stated naturally over time

## Hallucination Control

The system now has explicit guardrails in [llm.py](./backend/app/services/llm.py).

### Current Anti-Hallucination Rules

- It is instructed not to invent user facts that are not grounded in memory or conversation logs.
- For memory-style questions like "what do you know about me", it should say it does not know yet if nothing is stored.
- For live questions like current news or stock prices, it should only answer as current if live context was actually fetched.
- Health answers always include a disclaimer.
- Generation temperature is kept low for more stable factual behavior.

This does not make hallucinations impossible, but it does make the assistant much more conservative and better grounded than before.

## Indian English And Indian Names

The system is tuned for Indian English in two places:

- Whisper gets an initial prompt with common Indian names and city names in [speech_to_text.py](./backend/app/services/speech_to_text.py)
- name extraction in [llm.py](./backend/app/services/llm.py) now handles multi-token names like `Siddharth Reddy`, `Aishwarya Nair`, `Priya Sharma`

This improves transcription and fact extraction during onboarding, especially for names and places.

## Architecture

### Backend

- [main.py](./backend/app/main.py): FastAPI app, REST routes, WebSocket route
- [assistant.py](./backend/app/services/assistant.py): end-to-end orchestration
- [speech_to_text.py](./backend/app/services/speech_to_text.py): Whisper transcription
- [voice_stack.py](./backend/app/services/voice_stack.py): speaker embeddings and matching
- [memory_store.py](./backend/app/services/memory_store.py): Chroma / JSON memory retrieval
- [conversation_store.py](./backend/app/services/conversation_store.py): persistent recent conversation logs
- [llm.py](./backend/app/services/llm.py): response generation, fact extraction, guardrails
- [profile_store.py](./backend/app/services/profile_store.py): user profile persistence

### Frontend

- [App.tsx](./frontend/src/App.tsx): main assistant UI
- [MicButton.tsx](./frontend/src/components/MicButton.tsx): browser microphone capture
- [index.css](./frontend/src/index.css): assistant styling

## Local Setup

### Backend

1. Create a Python virtual environment if you want one.
2. Install backend dependencies:
   `pip install -r backend/requirements.txt`
3. Copy `backend/.env.example` to `backend/.env`
4. Add your `GROQ_API_KEY` if you want Groq responses
5. Start the backend:

```powershell
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### Frontend

1. Install frontend dependencies:
   `npm install`
2. Copy `frontend/.env.example` to `frontend/.env` if you want custom URLs
3. Start the frontend:

```powershell
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

### Open The App

- Frontend: `http://127.0.0.1:5173`
- Backend health: `http://127.0.0.1:8000/health`

## Fresh Start / Reset

To clear all enrolled users, memories, and conversation history, wipe:

- `data/users.json`
- `data/chroma`
- `data/conversations`
- `data/memories`
- `data/tmp_audio`

The current system has already been reset once and is now starting from a clean `users: 0` state.

## Current Status By Phase

### Implemented In Code

- Phase 0 foundation: speaker embedding extraction is integrated
- Phase 1 foundation: microphone audio -> Whisper -> voice ID pipeline exists
- Phase 2: per-user persistent memory and retrieval are implemented
- Phase 3: Groq-backed personalized responses are implemented
- Phase 4: conversational onboarding is implemented
- Phase 5: FastAPI REST + WebSocket backend is implemented
- Phase 6: React frontend is implemented
- Phase 7 safeguards: ambiguity handling, multi-sample speaker profiles, persistent memory, confirmation flow, and voice-profile adaptation are implemented

### Still Needing Real-World Validation

True Phase 7 completion still requires live testing with multiple real people:

- enroll 3 or more actual users
- test similar voices and borderline matches
- test noisy rooms and mic variation
- tune thresholds based on real false positives / false negatives
- verify re-enrollment quality over repeated use

So the system is Phase-7-aware in code, but still needs Phase-7 field testing.

## Notes

- If the backend says the port is already in use, it usually means another backend instance is already running.
- Whisper + Resemblyzer model load can take a little time on startup.
- If the frontend looks stale after changes, do a hard refresh.
