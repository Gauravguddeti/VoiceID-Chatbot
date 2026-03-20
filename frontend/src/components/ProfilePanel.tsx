import type { UserProfile } from "../lib/types";

type Props = {
  profile: UserProfile | null;
  healthLabel: string;
};

export function ProfilePanel({ profile, healthLabel }: Props) {
  return (
    <aside className="profile-panel">
      <div>
        <div className="eyebrow">System</div>
        <h2>Voice Memory</h2>
        <p className="muted">{healthLabel}</p>
      </div>

      <div className="profile-card">
        <div className="eyebrow">Active User</div>
        <h3>{profile?.name ?? "No identified speaker yet"}</h3>
        <p className="muted">Tone: {profile?.tone_preference ?? "casual"}</p>
        <p className="muted">Memories: {profile?.memory_count ?? 0}</p>
      </div>

      <div>
        <div className="eyebrow">Known Facts</div>
        {profile && Object.keys(profile.facts).length > 0 ? (
          <ul className="facts-list">
            {Object.entries(profile.facts).map(([key, value]) => (
              <li key={key}>
                <span>{key.replace(/_/g, " ")}</span>
                <strong>{value}</strong>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">Facts will appear here after onboarding and conversation.</p>
        )}
      </div>
    </aside>
  );
}
