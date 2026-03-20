import type { Speaker } from "../lib/types";

type Props = {
  speaker: Speaker | null;
  mode: string;
};

export function StatusBadge({ speaker, mode }: Props) {
  const label =
    speaker?.status === "known"
      ? `Hey ${speaker.user_name}`
      : speaker?.status === "uncertain"
        ? `Maybe ${speaker.user_name}`
        : "Unknown Voice";

  return (
    <div className="status-badge">
      <div>
        <span className={`status-dot ${speaker?.status ?? "unknown"}`} />
        <strong>{label}</strong>
      </div>
      <span className="status-mode">Mode: {mode}</span>
    </div>
  );
}
