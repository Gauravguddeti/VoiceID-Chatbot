type Props = {
  transcript: string;
  onboardingPrompt: string | null;
};

export function TranscriptPanel({ transcript, onboardingPrompt }: Props) {
  return (
    <section className="transcript-panel">
      <div className="panel-header">
        <div>
          <div className="eyebrow">Live Transcript</div>
          <h3>Utterance Feed</h3>
        </div>
        {onboardingPrompt ? <span className="prompt-pill">Onboarding Active</span> : null}
      </div>
      <p className="transcript-text">{transcript || "Speak or type to start the conversation."}</p>
      {onboardingPrompt ? <p className="prompt-copy">{onboardingPrompt}</p> : null}
    </section>
  );
}
