import { FormEvent, useEffect, useMemo, useRef, useState } from "react";

import { MicButton } from "./components/MicButton";
import { fetchHealth, WS_URL } from "./lib/api";
import type { HealthStatus, Message, Speaker, UserProfile } from "./lib/types";

function createId() {
  return `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function speakerLabel(speaker: Speaker | null) {
  if (!speaker) {
    return "Listening for a voice";
  }
  if (speaker.status === "known") {
    return `Talking with ${speaker.user_name}`;
  }
  if (speaker.status === "uncertain") {
    return `Maybe ${speaker.user_name}`;
  }
  return "New or unknown voice";
}

export default function App() {
  const socketRef = useRef<WebSocket | null>(null);
  const [connected, setConnected] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [speaker, setSpeaker] = useState<Speaker | null>(null);
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [transcript, setTranscript] = useState("");
  const [mode, setMode] = useState("chat");
  const [input, setInput] = useState("");
  const [voiceToken, setVoiceToken] = useState("gaurav-dev");
  const [onboardingPrompt, setOnboardingPrompt] = useState<string | null>(null);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [recording, setRecording] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    fetchHealth().then(setHealth).catch(() => undefined);

    const socket = new WebSocket(WS_URL);
    socketRef.current = socket;

    socket.onopen = () => setConnected(true);
    socket.onclose = () => setConnected(false);
    socket.onerror = () => {
      setConnected(false);
      setErrorMessage("The assistant connection dropped. Refresh the page or restart the dev servers.");
    };
    socket.onmessage = (event) => {
      const payload = JSON.parse(event.data);

      if (payload.type === "error") {
        setErrorMessage(payload.message);
        return;
      }

      if (payload.type === "transcript") {
        if (payload.text) {
          setTranscript(payload.text);
          setMessages((current) => {
            const last = current[current.length - 1];
            if (last?.role === "user" && last.text === payload.text) {
              return current;
            }
            return [...current, { id: createId(), role: "user", text: payload.text }];
          });
        }
      }

      if (payload.type === "speaker") {
        setSpeaker(payload.speaker);
        setMode(payload.mode);
      }

      if (payload.type === "profile") {
        setProfile(payload.profile);
      }

      if (payload.type === "assistant_message") {
        setMessages((current) => [
          ...current,
          {
            id: createId(),
            role: "assistant",
            text: payload.text,
            meta: payload.provider ? `provider: ${payload.provider}` : undefined,
          },
        ]);
        setOnboardingPrompt(payload.onboardingPrompt ?? null);
        setErrorMessage(null);
      }
    };

    return () => socket.close();
  }, []);

  const latestAssistant = [...messages].reverse().find((message) => message.role === "assistant");
  const recentMessages = messages.slice(-4);

  const systemLabel = useMemo(() => {
    if (!health) {
      return "Waking up the voice stack";
    }
    return `${health.llm_provider.toUpperCase()} active • Whisper ${health.whisper_available ? "ready" : "offline"} • Voice ID ${health.voice_id_available ? "ready" : "offline"}`;
  }, [health]);

  const orbStatus = useMemo(() => {
    if (!connected) {
      return "Disconnected";
    }
    if (recording) {
      return "Listening... say a full sentence, then tap again.";
    }
    if (onboardingPrompt) {
      return onboardingPrompt;
    }
    if (speaker?.status === "known") {
      return `Ready for ${speaker.user_name}'s next request.`;
    }
    return "Tap the center orb and speak naturally.";
  }, [connected, onboardingPrompt, recording, speaker]);

  function sendTextTurn(event: FormEvent) {
    event.preventDefault();
    if (!input.trim() || !socketRef.current || socketRef.current.readyState !== WebSocket.OPEN) {
      return;
    }
    setMessages((current) => [...current, { id: createId(), role: "user", text: input.trim() }]);
    socketRef.current.send(
      JSON.stringify({
        type: "text_turn",
        transcript: input.trim(),
        voiceToken: voiceToken.trim() || undefined,
      }),
    );
    setInput("");
  }

  function handleAudioCapture(data: string, mimeType: string) {
    if (!socketRef.current || socketRef.current.readyState !== WebSocket.OPEN) {
      setErrorMessage("The assistant socket is not connected yet.");
      return;
    }
    socketRef.current.send(JSON.stringify({ type: "audio_turn", data, mimeType }));
  }

  return (
    <div className="voice-shell">
      <div className="voice-backdrop" />
      <main className="voice-stage">
        <section className="voice-left-rail glass-panel">
          <div>
            <div className="mini-label">Assistant</div>
            <h1>VoiceID</h1>
            <p className="support-copy">A personal voice agent that learns who is speaking and remembers what matters.</p>
          </div>

          <div className="status-stack">
            <div className="status-chip">{connected ? "Connected" : "Offline"}</div>
            <div className="support-copy">{systemLabel}</div>
          </div>

          <div className="memory-card">
            <div className="mini-label">Recognized User</div>
            <strong>{profile?.name ?? speaker?.user_name ?? "Waiting to meet you"}</strong>
            <span>{speakerLabel(speaker)}</span>
            <span>{profile ? `${profile.memory_count ?? 0} stored memories` : "No saved memories yet"}</span>
          </div>

          <div className="memory-card">
            <div className="mini-label">Known Facts</div>
            {profile && Object.keys(profile.facts).length > 0 ? (
              <ul className="fact-pills">
                {Object.entries(profile.facts).slice(0, 5).map(([key, value]) => (
                  <li key={key}>{`${key.replace(/_/g, " ")}: ${value}`}</li>
                ))}
              </ul>
            ) : (
              <span>Facts appear after onboarding and conversation.</span>
            )}
          </div>
        </section>

        <section className="voice-center">
          <div className="hero-copy">
            <div className="mini-label">Voice-first assistant</div>
            <h2>One tap. Natural conversation. Persistent memory.</h2>
            <p className="support-copy">Speak normally. If the voice is new, the assistant should guide onboarding while learning the speaker in the background.</p>
          </div>

          <div className={`orb-shell ${recording ? "recording" : ""} ${connected ? "online" : "offline"}`}>
            <div className="orb-ring orb-ring-one" />
            <div className="orb-ring orb-ring-two" />
            <div className="orb-ring orb-ring-three" />
            <div className="orb-core glass-panel">
              <MicButton
                connected={connected}
                onCaptureComplete={handleAudioCapture}
                onRecordingChange={setRecording}
                onError={setErrorMessage}
              />
            </div>
          </div>

          <div className="orb-caption glass-panel">
            <div className="orb-status">{orbStatus}</div>
            <div className="orb-substatus">{transcript || latestAssistant?.text || "Your live transcript and latest reply will appear here."}</div>
          </div>

          {errorMessage ? <div className="error-banner glass-panel">{errorMessage}</div> : null}

          <details className="dev-panel glass-panel">
            <summary>Text fallback and dev controls</summary>
            <form className="dev-composer" onSubmit={sendTextTurn}>
              <input
                value={input}
                onChange={(event) => setInput(event.target.value)}
                placeholder="Type here if you want to test without speaking"
              />
              <input
                value={voiceToken}
                onChange={(event) => setVoiceToken(event.target.value)}
                placeholder="Dev voice token"
              />
              <button type="submit">Send</button>
            </form>
          </details>
        </section>

        <aside className="voice-right-rail">
          <div className="conversation-card glass-panel">
            <div className="mini-label">Live Mode</div>
            <strong>{mode}</strong>
            <span>{onboardingPrompt ?? "Normal voice conversation"}</span>
          </div>

          {recentMessages.length > 0 ? (
            recentMessages.map((message, index) => (
              <article key={message.id} className={`floating-turn glass-panel ${message.role} turn-${index}`}>
                <div className="turn-role">{message.role === "assistant" ? "Assistant" : "You"}</div>
                <p>{message.text}</p>
              </article>
            ))
          ) : (
            <article className="floating-turn glass-panel assistant turn-0">
              <div className="turn-role">Assistant</div>
              <p>The most recent voice turns will float here while you talk.</p>
            </article>
          )}
        </aside>
      </main>
    </div>
  );
}
