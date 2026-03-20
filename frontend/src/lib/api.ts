import type { HealthStatus } from "./types";

const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export const WS_URL = import.meta.env.VITE_WS_URL ?? "ws://localhost:8000/ws/chat";

export async function fetchHealth(): Promise<HealthStatus> {
  const response = await fetch(`${API_URL}/health`);
  if (!response.ok) {
    throw new Error("Failed to fetch backend health");
  }
  return response.json();
}
