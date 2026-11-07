export interface Alert {
  id: string;
  ts: string;
  src_ip: string;
  predicted_class: string;
  confidence: number;
  auto_banned: boolean;
  status: string;
}

export interface Snapshot {
  id: string;
  commit_sha: string;
  merged_at: string | null;
  pr_number: number | null;
  author: string | null;
  check_result: string | null;
  override: boolean;
  data: {
    routes?: { key: string }[];
    open_findings?: unknown[];
  };
  summary: string | null;
  summary_trust: string | null;
}

export interface JournalEntry {
  id: string;
  kind: string;
  author: string | null;
  created_at: string;
  pr_number: number | null;
  files: string[] | null;
  route_keys: string[] | null;
  body: string | null;
  source: string | null;
  trust_level: string;
}

const API_BASE = import.meta.env.VITE_API_BASE ?? "/api";

async function getJson<T>(path: string, token: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (response.status === 401) {
    throw new Error("Session expired. Sign in again.");
  }
  if (!response.ok) {
    throw new Error(`Could not load ${path}.`);
  }
  return (await response.json()) as T;
}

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

export function listAlerts(token: string): Promise<Alert[]> {
  return getJson<Alert[]>("/alerts", token);
}

export function listSnapshots(token: string): Promise<Snapshot[]> {
  return getJson<Snapshot[]>("/snapshots", token);
}

export function listJournal(token: string): Promise<JournalEntry[]> {
  return getJson<JournalEntry[]>("/journal", token);
}
