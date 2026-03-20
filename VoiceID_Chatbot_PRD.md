# 🎙️ VoiceID Chatbot Agent
## Product Requirements Document

| | |
|---|---|
| **Version** | v1.0 |
| **Status** | Draft |
| **Date** | March 2026 |
| **Author** | Gaurav |
| **Stack** | React + FastAPI + Local/Free APIs |

---

## ⚠️ Build Philosophy

> **Do it phase by phase. Do NOT move to the next phase until the current phase is fully tested, working, and validated.**
>
> Each phase has a clear validation checklist at the end. Only when every item in that checklist passes do you proceed. This is non-negotiable — skipping ahead will cause compounding bugs that are hard to trace.

---

## 1. Product Overview

VoiceID Chatbot Agent is a multi-user voice-authenticated AI assistant that identifies who is speaking, registers new users naturally through conversational voice sampling, and maintains per-person persistent memory and context — all powered by open-source tools and free APIs.

Unlike standard chatbots, this system knows **WHO** it's talking to before responding. Each user gets a personalized experience — their own chat history, preferences, known facts, and context — retrieved via RAG (Retrieval-Augmented Generation) from a per-user vector store.

| | |
|---|---|
| **Problem** | Most voice assistants don't know who's speaking. Context resets every session. No personalization. |
| **Solution** | Voice fingerprinting identifies users. New users are onboarded via natural conversation. Memory persists per-person via RAG. |
| **Users** | 2–5 people (Gaurav + friends), local-first, privacy-preserving |
| **Interface** | React frontend + FastAPI backend. Mic input, real-time voice processing. |

---

## 2. Goals & Non-Goals

### ✅ Goals

- Identify known users by voice within 2–3 seconds of speaking
- Onboard new users naturally through a casual multi-turn conversation (collecting voice samples in the background)
- Remember each user's name, preferences, past topics, and personal facts across sessions
- Answer questions on any topic: stocks, health, news, general knowledge, personal chat
- Use RAG to retrieve relevant per-user memory before generating each response
- Store conversation history and user profiles locally in ChromaDB
- Support real-time voice I/O via browser mic and text-to-speech output

### ❌ Non-Goals (v1)

- Support more than 10 simultaneous users — not designed for scale
- Handle voice authentication as a security mechanism — this is identification, not authorization
- Transcribe or process pre-recorded audio files
- Support multiple languages — English only in v1
- Integrate with smart home devices or external hardware

---

## 3. User Flows

### 3.1 Known User Flow

```
User speaks
  → Voice embedding extracted
  → Cosine similarity match against saved profiles
  → Match score > 0.80
  → Greet by name
  → Load user memory from RAG
  → Respond in context
```

### 3.2 New User Onboarding Flow

This is the most novel part of the system. Instead of asking the user to "record your voice," the system collects voice samples **naturally during an onboarding conversation**. The questions are designed to elicit varied, natural speech patterns.

| Step | System Says | What's Actually Happening |
|---|---|---|
| 1 | "Hey, this voice sounds new! Mind telling me your name?" | First voice sample recorded, embedding extracted, no match found |
| 2 | "Nice to meet you [Name]! What do you do?" | Second sample collected — varied sentence triggers better embedding |
| 3 | "Interesting! What kind of food are you into?" | Third sample — casual, different energy = richer vocal data |
| 4 | "Cool! Don't worry, I'm just learning your voice to recognize you later. Where do you study or work?" | Fourth sample, transparent disclosure, continued enrollment |
| 5 | "Awesome, got it! You're all set. What's on your mind?" | Voice profile saved. User object created. RAG memory initialized. |

### 3.3 Ambiguous Voice Flow

If cosine similarity is between **0.55–0.75** (uncertain zone), the system asks a soft confirmation:

> *"Hey, is that you Gaurav?"*

Rather than misidentifying or triggering full onboarding. If confirmed, the embedding is slightly updated. If denied, full onboarding triggers.

---

## 4. System Architecture

### 4.1 High-Level Architecture — 5 Layers

| Layer | Components & Role |
|---|---|
| 🎙️ **Voice Input** | Browser mic → MediaRecorder API → WebSocket stream to FastAPI backend |
| 🔍 **Voice ID Layer** | Resemblyzer (speaker embeddings) → cosine similarity → match / new / uncertain decision |
| 🧠 **LLM Layer** | Groq API (free tier, llama-3-70b) or Ollama locally — generates responses |
| 📚 **RAG Memory Layer** | ChromaDB (local vector store) — per-user collections — retrieved before every LLM call |
| 🖥️ **Frontend** | React app — mic control, real-time transcript, speaker badge, chat UI |

### 4.2 RAG Memory Architecture

RAG is used not just for external knowledge — it's the core of per-user **personal memory retrieval**.

#### Memory Types (stored per user in ChromaDB)

- **Episodic Memory** — past conversation summaries ("Gaurav asked about Bitcoin on March 10")
- **Semantic Memory** — facts about the user ("Gaurav likes spicy food", "studies CS at XYZ")
- **Preference Memory** — topics they care about, communication style, tone
- **World Knowledge Cache** — recent queries + answers cached to avoid re-fetching

#### RAG Pipeline (per request)

```
1. User speaks → transcribed by Whisper
2. Voice ID resolves user identity
3. Query embedding generated from user's message
4. Top-K relevant memories retrieved from that user's ChromaDB collection
5. Retrieved context + user query → injected into LLM system prompt
6. LLM generates personalized response
7. New turn summarized + stored back into ChromaDB
```

#### Memory Update Strategy

Every conversation turn is summarized asynchronously after the response is sent. Summaries are embedded and upserted into ChromaDB. Old memories are scored by **recency + frequency** — frequently accessed memories get boosted, stale ones decay. This mirrors how Claude/GPT manage long-term context.

---

## 5. Tech Stack

| Component | Tool / Library | Why / Notes |
|---|---|---|
| Speech-to-Text | OpenAI Whisper (local) | Free, runs locally, very accurate |
| Voice Embeddings | Resemblyzer | Open source, great speaker diarization |
| LLM | Groq API (llama-3-70b) | Free tier, fast inference, no GPU needed |
| LLM (offline fallback) | Ollama (Mistral 7B) | Fully local if no internet |
| Vector DB | ChromaDB | Free, local, easy per-user collections |
| Embeddings | sentence-transformers | Free, runs locally, fast |
| Backend | FastAPI + WebSockets | Real-time voice streaming support |
| Frontend | React + TailwindCSS | Clean UI, mic controls, speaker badge |
| TTS Output | pyttsx3 / gTTS | Free text-to-speech for voice replies |
| Web Search | DuckDuckGo API (free) | For real-time queries (stocks, news) |

---

## 6. Data Models

### UserProfile

| Field | Type | Description |
|---|---|---|
| `user_id` | UUID | Unique identifier per person |
| `name` | string | Set during onboarding conversation |
| `voice_embedding` | float[256] | Resemblyzer D-vector, stored as numpy array |
| `chroma_collection` | string | Name of their personal ChromaDB collection |
| `created_at` | datetime | First time registered |
| `last_seen` | datetime | Last interaction timestamp |
| `facts` | JSON | Key facts: job, food, hobbies, study etc. |
| `tone_preference` | string | casual / formal — learned over time |

### MemoryChunk (ChromaDB document)

| Field | Type | Description |
|---|---|---|
| `chunk_id` | UUID | Unique memory entry |
| `user_id` | UUID | Owner of this memory |
| `content` | string | The raw memory text (summarized turn) |
| `embedding` | float[384] | sentence-transformer embedding |
| `memory_type` | enum | episodic / semantic / preference / cache |
| `created_at` | datetime | When this memory was created |
| `access_count` | int | How often this chunk has been retrieved |
| `last_accessed` | datetime | For recency scoring in retrieval |

---

## 7. Feature Requirements

### 7.1 Voice Identification

- Extract d-vector embedding from each audio chunk using Resemblyzer
- Compare against all saved user embeddings using cosine similarity
- Threshold: `> 0.80` = known user, `0.55–0.80` = uncertain (ask confirmation), `< 0.55` = new user
- Enrollment: average 4–5 voice samples collected during onboarding conversation
- Re-enrollment: embedding updated (moving average) every 10 interactions to adapt to voice changes over time

### 7.2 Conversational Onboarding

- Triggered automatically when voice is unrecognized
- 5 questions asked naturally — name, occupation, food, study/work location + one free topic
- Each answer is simultaneously: (a) a voice sample, and (b) a fact extracted via NLP and stored in user profile
- User is informed their voice is being learned (transparency requirement)
- Full onboarding completes in a single natural conversation

### 7.3 RAG-Powered Memory

- Every LLM call includes top-3 most relevant memory chunks from the user's ChromaDB collection
- Retrieval uses hybrid search: semantic similarity + recency score
- After each turn, a 1–2 sentence summary is generated and stored back into ChromaDB
- Facts explicitly stated by user ("I work at X", "I hate Y") trigger immediate semantic memory write

### 7.4 Conversational Capabilities

- General knowledge and chat (any topic)
- Live stock prices via `yfinance` (free)
- Health Q&A — general information only, disclaimer always included
- News and current events via web search tool
- Casual conversation with tone matching per user preference

### 7.5 Frontend UI

- Live mic button with voice activity indicator
- Speaker badge showing identified user ("Hey Gaurav 👋") or "Unknown Voice"
- Real-time transcript panel
- Chat message history with speaker labels
- User profile panel showing known facts and memory count

---

## 8. Build Phases

> **CRITICAL: Complete and validate each phase fully before starting the next. Do not skip ahead.**

---

### Phase 0 — Voice ID Proof of Concept

**Goal:** Prove that Resemblyzer can distinguish between 2+ voices from mic input.

**Tasks:**
- Install Resemblyzer, record 3–5 seconds of your voice and a friend's voice
- Extract embeddings for both
- Compute cosine similarity between them — different voices should be < 0.6, same voice > 0.85
- Run a script that records a new clip and prints who it sounds like

**✅ Validation Checklist:**
- [ ] Resemblyzer installed and running locally
- [ ] Two voice embeddings extracted and stored as numpy arrays
- [ ] Cosine similarity correctly separates the two voices
- [ ] New audio clip correctly matched to the right person via similarity threshold
- [ ] No crashes, clean terminal output

---

### Phase 1 — Whisper + Voice ID Pipeline

**Goal:** Full audio → text + speaker identity in a single pipeline from mic.

**Tasks:**
- Capture mic input in Python (use `sounddevice` or `pyaudio`)
- Pass audio through Whisper for transcription
- Pass same audio through Resemblyzer for speaker ID
- Print: `[Gaurav]: "what's the weather like today"` in terminal

**✅ Validation Checklist:**
- [ ] Mic captures audio cleanly
- [ ] Whisper transcribes correctly for both voices
- [ ] Speaker is correctly identified alongside the transcript
- [ ] Pipeline runs end-to-end in real time (not pre-recorded files)
- [ ] Unknown voice prints "Unknown" correctly

---

### Phase 2 — ChromaDB RAG Layer

**Goal:** Per-user memory storage and retrieval working in isolation.

**Tasks:**
- Set up ChromaDB locally
- Create a separate collection per user (e.g. `user_gaurav`, `user_arjun`)
- Write mock memory chunks for both users
- Write a retrieval function: given a query string + user_id → return top-3 relevant chunks
- Test that retrieval returns user-specific results only

**✅ Validation Checklist:**
- [ ] ChromaDB running locally, collections created per user
- [ ] Memory chunks stored with correct metadata (user_id, memory_type, timestamps)
- [ ] Query returns top-3 relevant chunks for the correct user
- [ ] User A's query never returns User B's memories
- [ ] Recency scoring works — recent memories rank higher when similarity is close

---

### Phase 3 — LLM Integration with Memory Context

**Goal:** LLM responds using injected user memory — personalized responses working.

**Tasks:**
- Connect to Groq API (get free API key at console.groq.com)
- Build system prompt template that injects: user name + retrieved memory chunks + current query
- Send query + context → get response
- Verify the LLM actually uses the injected memory in its answer
- Add async post-turn summarization: after each response, summarize the turn and write it back to ChromaDB

**✅ Validation Checklist:**
- [ ] Groq API connected and responding
- [ ] System prompt correctly injects user name and top-3 memory chunks
- [ ] LLM response references the injected context (e.g. uses the user's name, mentions known facts)
- [ ] Post-turn summary generated and stored back into ChromaDB after each exchange
- [ ] Tested with two different users — responses are personalized differently

---

### Phase 4 — Conversational Onboarding Flow

**Goal:** Unknown voice triggers natural onboarding, voice enrolled, facts extracted and stored.

**Tasks:**
- Build the 5-question onboarding conversation flow
- Each answer recorded as a voice sample → appended to enrollment buffer
- After 5 answers, average the embeddings → save as new user's voice profile
- Extract facts from answers using LLM (name, job, food preference, etc.) → store in UserProfile JSON
- Initialize ChromaDB collection for the new user
- After onboarding, the user is immediately recognized on next speak

**✅ Validation Checklist:**
- [ ] Unknown voice correctly triggers onboarding (not false-triggered for known users)
- [ ] All 5 questions asked in natural conversational flow
- [ ] Voice profile enrolled and saved — user recognized on the VERY NEXT utterance after onboarding
- [ ] Facts correctly extracted from answers and stored in UserProfile
- [ ] New user's ChromaDB collection created and initialized
- [ ] Transparency message delivered ("I'm just learning your voice…")

---

### Phase 5 — FastAPI Backend

**Goal:** All pipeline logic exposed via clean API endpoints and WebSocket for real-time audio.

**Tasks:**
- Wrap the full pipeline in FastAPI
- WebSocket endpoint for real-time audio streaming from browser
- REST endpoints: `GET /users`, `GET /users/{id}/memory`, `DELETE /users/{id}`, `POST /users/{id}/forget`
- Serve transcription + speaker ID + LLM response back through the WebSocket

**✅ Validation Checklist:**
- [ ] WebSocket streams audio from browser to backend without lag
- [ ] Full pipeline (audio → ID → RAG → LLM → response) runs through the API
- [ ] REST endpoints return correct data
- [ ] Two browser tabs (simulating two users) handled correctly without mixing context
- [ ] Error handling: mic disconnect, unknown audio format, API timeout all handled gracefully

---

### Phase 6 — React Frontend

**Goal:** Full working UI — mic, real-time transcript, speaker badge, chat history.

**Tasks:**
- Build mic button with WebSocket connection to FastAPI
- Speaker badge component: shows identified user's name or "Unknown Voice 🎙️"
- Real-time transcript panel (streams as Whisper transcribes)
- Chat history panel with speaker labels per message
- User profile panel: shows name, known facts, memory count
- Onboarding UI: highlight when system is asking onboarding questions

**✅ Validation Checklist:**
- [ ] Mic button connects to backend WebSocket cleanly
- [ ] Speaker badge updates correctly per utterance
- [ ] Transcript streams in real time (not batch)
- [ ] Chat history shows correct speaker label per message
- [ ] Profile panel shows correct facts for identified user
- [ ] Onboarding mode visually distinct from normal chat mode
- [ ] Tested end-to-end: speak → identified → response shown in UI

---

### Phase 7 — Multi-User Testing & Polish

**Goal:** Full system works reliably with 3+ real users, edge cases handled.

**Tasks:**
- Enroll 3+ real people and run full conversations with each
- Test ambiguous voice threshold — does it ask confirmation correctly?
- Test re-enrollment: does the embedding update after 10+ sessions?
- Test memory decay: old irrelevant memories don't pollute responses
- Write a clean README with setup instructions
- Record a short demo video showing the full flow

**✅ Validation Checklist:**
- [ ] 3+ users enrolled and correctly identified consistently
- [ ] Ambiguous voice confirmation works without false positives
- [ ] RAG retrieval stays relevant — no old/stale memory bleeding into responses
- [ ] System handles simultaneous onboarding (new user while another is chatting) gracefully
- [ ] README covers: install, run, enroll a user, add Groq API key
- [ ] Demo video recorded showing: new user onboarding → recognition → personalized chat

---

## 9. Open Questions

| Question | Option A | Option B |
|---|---|---|
| How to handle background noise during voice ID? | VAD (silero-vad) to strip non-speech before embedding | Whisper's built-in silence detection |
| LLM: Groq (cloud, fast) vs Ollama (local, private)? | Groq for speed and quality | Ollama for full privacy — no data leaves machine |
| Should voice re-enrollment happen automatically or manually? | Auto: update embedding every N sessions | Manual: only when user requests it |
| Memory pruning strategy? | Time-decay: delete if not accessed in 30 days | Keep everything, use score to rank retrieval |
| Should facts from onboarding be editable? | Yes, via profile UI panel | Auto-overwritten when contradicted in chat |

---

*VoiceID Chatbot Agent — PRD v1.0 — Gaurav — March 2026*
