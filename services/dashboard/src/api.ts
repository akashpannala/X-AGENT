export interface Alert {
  id: string;
  ts: string;
  src_ip: string;
  predicted_class: string;
  confidence: number;
  auto_banned: boolean;
  status: string;
}

export interface Finding {
  file: string;
  line: number;
  function: string;
  cwe: string | null;
  confidence: number;
  explanation: string;
  fix: string | null;
}

export interface Snapshot {
  id: string;
  commit_sha: string;
  repo: string | null;
  merged_at: string | null;
  pr_number: number | null;
  author: string | null;
  check_result: string | null;
  override: boolean;
  data: {
    routes?: { key: string }[];
    open_findings?: Finding[];
  };
  summary: string | null;
  summary_trust: string | null;
}

export interface JournalEntry {
  id: string;
  kind: string;
  repo: string | null;
  author: string | null;
  created_at: string;
  pr_number: number | null;
  files: string[] | null;
  route_keys: string[] | null;
  body: string | null;
  source: string | null;
  trust_level: string;
}

export interface RepoConnection {
  id: string;
  repo: string;
  provider: string;
  token_hint: string;
  enabled: boolean;
  poll_interval_seconds: number;
  last_polled_at: string | null;
  last_error: string | null;
  created_at: string;
}

export interface QualityIssue {
  file: string;
  line: number;
  code: string;
  message: string;
}

export interface PullRequestReview {
  id: string;
  connection_id: string;
  repo: string;
  pr_number: number;
  head_sha: string;
  state: string;
  severity: string;
  reviewed_functions: number;
  findings: {
    failed?: boolean;
    blocking?: Finding[];
    quality?: QualityIssue[];
  };
  comment_url: string | null;
  created_at: string;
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

async function sendJson<T>(
  method: string,
  path: string,
  token: string,
  body?: unknown,
): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    method,
    headers: {
      Authorization: `Bearer ${token}`,
      ...(body === undefined ? {} : { "Content-Type": "application/json" }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (response.status === 401) {
    throw new Error("Session expired. Sign in again.");
  }
  if (!response.ok) {
    throw new Error(`Request to ${path} failed.`);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export function listConnections(token: string): Promise<RepoConnection[]> {
  return getJson<RepoConnection[]>("/connections", token);
}

export function addConnection(
  token: string,
  repo: string,
  repoToken: string,
): Promise<RepoConnection> {
  return sendJson<RepoConnection>("POST", "/connections", token, {
    repo,
    token: repoToken,
  });
}

export function checkConnection(
  token: string,
  connectionId: string,
): Promise<{ ok: boolean; error: string | null }> {
  return sendJson<{ ok: boolean; error: string | null }>(
    "POST",
    `/connections/${connectionId}/check`,
    token,
  );
}

export function removeConnection(
  token: string,
  connectionId: string,
): Promise<void> {
  return sendJson<void>("DELETE", `/connections/${connectionId}`, token);
}

export function listReviews(token: string): Promise<PullRequestReview[]> {
  return getJson<PullRequestReview[]>("/reviews", token);
}
