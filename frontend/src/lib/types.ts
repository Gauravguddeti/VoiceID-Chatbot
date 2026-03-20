export type Role = "user" | "assistant";

export type Message = {
  id: string;
  role: Role;
  text: string;
  meta?: string;
};

export type Speaker = {
  status: "known" | "uncertain" | "unknown";
  user_id?: string | null;
  user_name?: string | null;
  score: number;
};

export type UserProfile = {
  user_id: string;
  name: string;
  facts: Record<string, string>;
  tone_preference: string;
  interaction_count: number;
  memory_count?: number;
  last_seen?: string;
};

export type HealthStatus = {
  status: string;
  voice_id_available: boolean;
  whisper_available: boolean;
  llm_provider: string;
  users: number;
};
