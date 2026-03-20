import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";

export type MicButtonHandle = {
  beginListening: () => Promise<void>;
  stopListening: (mode?: "send" | "discard") => void;
  isListening: () => boolean;
};

type Props = {
  connected: boolean;
  onCaptureComplete: (payload: string, mimeType: string) => void;
  onRecordingChange?: (recording: boolean) => void;
  onError?: (message: string) => void;
  onClick?: () => void;
};

const SILENCE_THRESHOLD = 0.018;
const SILENCE_MS = 1100;
const MIN_SPEECH_MS = 550;
const NO_SPEECH_TIMEOUT_MS = 12000;

function toBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onloadend = () => {
      const result = reader.result;
      if (typeof result !== "string") {
        reject(new Error("Failed to read audio blob"));
        return;
      }
      const [, base64] = result.split(",");
      resolve(base64 ?? "");
    };
    reader.onerror = () => reject(reader.error ?? new Error("Failed to read audio blob"));
    reader.readAsDataURL(blob);
  });
}

export const MicButton = forwardRef<MicButtonHandle, Props>(function MicButton(
  { connected, onCaptureComplete, onRecordingChange, onError, onClick },
  ref,
) {
  const [recording, setRecording] = useState(false);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const mimeTypeRef = useRef("audio/webm");
  const stopModeRef = useRef<"send" | "discard">("send");
  const audioContextRef = useRef<AudioContext | null>(null);
  const analyserRef = useRef<AnalyserNode | null>(null);
  const sourceRef = useRef<MediaStreamAudioSourceNode | null>(null);
  const frameRef = useRef<number | null>(null);
  const speechDetectedRef = useRef(false);
  const speechStartedAtRef = useRef(0);
  const lastSpeechAtRef = useRef(0);
  const recordingStartedAtRef = useRef(0);

  useEffect(() => {
    return () => {
      if (frameRef.current !== null) {
        cancelAnimationFrame(frameRef.current);
      }
      recorderRef.current?.stop();
      cleanupStream();
    };
  }, []);

  useImperativeHandle(ref, () => ({
    beginListening,
    stopListening,
    isListening: () => recording,
  }));

  async function beginListening() {
    if (recording) {
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      const mimeType = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
        ? "audio/webm;codecs=opus"
        : MediaRecorder.isTypeSupported("audio/webm")
          ? "audio/webm"
          : "audio/ogg";
      const recorder = new MediaRecorder(stream, { mimeType });

      chunksRef.current = [];
      stopModeRef.current = "send";
      mimeTypeRef.current = mimeType;
      streamRef.current = stream;
      recorderRef.current = recorder;
      speechDetectedRef.current = false;
      speechStartedAtRef.current = 0;
      lastSpeechAtRef.current = 0;
      recordingStartedAtRef.current = Date.now();

      recorder.ondataavailable = (event) => {
        if (event.data.size) {
          chunksRef.current.push(event.data);
        }
      };

      recorder.onstop = async () => {
        const shouldSend = stopModeRef.current === "send";
        const blob = new Blob(chunksRef.current, { type: mimeTypeRef.current });
        chunksRef.current = [];
        cleanupStream();
        setRecording(false);
        onRecordingChange?.(false);

        if (!shouldSend) {
          return;
        }
        if (!blob.size) {
          onError?.("I didn't catch any microphone audio. Please try once more.");
          return;
        }

        try {
          const base64 = await toBase64(blob);
          onCaptureComplete(base64, mimeTypeRef.current);
        } catch (error) {
          const message = error instanceof Error ? error.message : "Failed to prepare recorded audio.";
          onError?.(message);
        }
      };

      recorder.start();
      await setupVoiceActivityDetection(stream);
      setRecording(true);
      onRecordingChange?.(true);
      runVoiceActivityLoop();
    } catch (error) {
      const message = error instanceof Error ? error.message : "Microphone permission was denied.";
      onError?.(message);
      cleanupStream();
      setRecording(false);
      onRecordingChange?.(false);
    }
  }

  function stopListening(mode: "send" | "discard" = "send") {
    stopModeRef.current = mode;
    if (frameRef.current !== null) {
      cancelAnimationFrame(frameRef.current);
      frameRef.current = null;
    }
    const recorder = recorderRef.current;
    if (recorder && recorder.state !== "inactive") {
      recorder.stop();
      return;
    }
    cleanupStream();
    setRecording(false);
    onRecordingChange?.(false);
  }

  async function setupVoiceActivityDetection(stream: MediaStream) {
    const audioContext = new AudioContext();
    const source = audioContext.createMediaStreamSource(stream);
    const analyser = audioContext.createAnalyser();
    analyser.fftSize = 2048;
    source.connect(analyser);
    audioContextRef.current = audioContext;
    sourceRef.current = source;
    analyserRef.current = analyser;
  }

  function runVoiceActivityLoop() {
    const analyser = analyserRef.current;
    if (!analyser) {
      return;
    }

    const data = new Uint8Array(analyser.fftSize);
    const tick = () => {
      analyser.getByteTimeDomainData(data);
      const rms = calculateRms(data);
      const now = Date.now();

      if (rms > SILENCE_THRESHOLD) {
        if (!speechDetectedRef.current) {
          speechDetectedRef.current = true;
          speechStartedAtRef.current = now;
        }
        lastSpeechAtRef.current = now;
      }

      const speechDuration = speechDetectedRef.current ? now - speechStartedAtRef.current : 0;
      const silenceDuration = speechDetectedRef.current ? now - lastSpeechAtRef.current : 0;
      const idleDuration = now - recordingStartedAtRef.current;

      if (speechDetectedRef.current && speechDuration >= MIN_SPEECH_MS && silenceDuration >= SILENCE_MS) {
        stopListening("send");
        return;
      }

      if (!speechDetectedRef.current && idleDuration >= NO_SPEECH_TIMEOUT_MS) {
        stopListening("discard");
        onError?.("I was listening but didn't hear speech. Tap again and speak naturally.");
        return;
      }

      frameRef.current = requestAnimationFrame(tick);
    };

    frameRef.current = requestAnimationFrame(tick);
  }

  function cleanupStream() {
    recorderRef.current = null;
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    sourceRef.current?.disconnect();
    sourceRef.current = null;
    analyserRef.current?.disconnect();
    analyserRef.current = null;
    if (audioContextRef.current) {
      void audioContextRef.current.close();
      audioContextRef.current = null;
    }
  }

  return (
    <button className={`mic-button ${recording ? "recording" : ""}`} onClick={onClick} disabled={!connected}>
      <span className="mic-core-icon">{recording ? "Stop" : "Talk"}</span>
    </button>
  );
});

function calculateRms(data: Uint8Array) {
  let sumSquares = 0;
  for (const value of data) {
    const normalized = (value - 128) / 128;
    sumSquares += normalized * normalized;
  }
  return Math.sqrt(sumSquares / data.length);
}
