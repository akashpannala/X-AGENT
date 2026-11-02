export interface Alert {
  id: string;
  ts: string;
  src_ip: string;
  predicted_class: string;
  confidence: number;
  auto_banned: boolean;
  status: string;
}

const API_BASE = import.meta.env.VITE_API_BASE ?? "/api";

export async function login(password: string): Promise<string> {
  const response = await fetch(`${API_BASE}/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password }),
  });
  if (!response.ok) {
    throw new Error("Sign in failed. Check the admin password.");
  }
  const body = (await response.json()) as { token: string };
  return body.token;
}

export async function listAlerts(token: string): Promise<Alert[]> {
  const response = await fetch(`${API_BASE}/alerts`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (response.status === 401) {
    throw new Error("Session expired. Sign in again.");
  }
  if (!response.ok) {
    throw new Error("Could not load alerts.");
  }
  return (await response.json()) as Alert[];
}
