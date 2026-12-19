export interface Project {
  id: string;
  name: string;
  repo: string | null;
  github_installed: boolean;
  github_connected: boolean;
  github_error: string | null;
  site_url: string | null;
  vercel_project_id: string | null;
  vercel_team_id: string | null;
  vercel_token_hint: string | null;
  telemetry_configured: boolean;
  log_retention_days: number;
  telemetry_last_pulled_at: string | null;
  telemetry_last_error: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProjectCreateInput {
  name: string;
  repo: string;
  site_url?: string;
  vercel_project_id?: string;
  vercel_team_id?: string;
  vercel_token?: string;
}

export interface ProjectUpdateInput {
  name?: string;
  repo?: string;
  site_url?: string | null;
  vercel_project_id?: string | null;
  vercel_team_id?: string | null;
  vercel_token?: string;
}

export interface RepoCheckResult {
  id: string;
  project_id: string;
  ok: boolean;
  error: string | null;
}

export interface RuntimeLog {
  id: string;
  project_id: string;
  ts: string;
  src_ip: string | null;
  method: string | null;
  path: string | null;
  query: string | null;
  status: number | null;
  size: number | null;
  duration_ms: number | null;
  user_agent: string | null;
  session_id: string | null;
  app_version: string | null;
  source: string;
  source_id: string | null;
  raw: Record<string, unknown>;
  received_at: string;
  expires_at: string;
}

export interface Alert {
  id: string;
  project_id: string;
  ts: string;
  src_ip: string;
  predicted_class: string;
  confidence: number;
  window: Record<string, unknown>;
  top_features: unknown[];
  endpoints: unknown[];
  app_version: string;
  model_versions: Record<string, unknown>;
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
  project_id: string;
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
  project_id: string;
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

export interface QualityIssue {
  file: string;
  line: number;
  code: string;
  message: string;
}

export interface PullRequestReview {
  id: string;
  project_id: string;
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

export interface Report {
  id: string;
  project_id: string;
  alert_id: string;
  hypothesis: string | null;
  severity: string | null;
  severity_inputs: Record<string, unknown> | null;
  suggested_fix: string | null;
  evidence: unknown[] | null;
  memory_citations: unknown[] | null;
  complete: boolean;
  acknowledged_by: string | null;
  acknowledged_at: string | null;
  created_at: string;
}

export interface Ban {
  id: string;
  project_id: string;
  ip: string;
  source: string;
  reason: string | null;
  alert_id: string | null;
  created_by: string | null;
  created_at: string;
  expires_at: string | null;
  revoked_at: string | null;
  sync_state: string;
  sync_error: string | null;
  vercel_rule_id: string | null;
  sync_attempted_at: string | null;
  synced_at: string | null;
}

export interface AllowlistEntry {
  project_id: string;
  ip: string;
  note: string | null;
}

export interface MemoryChunk {
  id: string;
  source: string;
  ref_id: string | null;
  title: string | null;
  text: string;
}

const API_BASE = import.meta.env.VITE_API_BASE ?? "/api";

async function errorMessage(response: Response, path: string): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string" && body.detail) {
      return body.detail;
    }
    if (Array.isArray(body.detail)) {
      const messages = body.detail
        .map((item) =>
          typeof item === "object" && item && "msg" in item
            ? String((item as { msg: unknown }).msg)
            : "",
        )
        .filter(Boolean);
      if (messages.length) return messages.join("; ");
    }
  } catch {
    // Fall back to the HTTP status below.
  }
  return `Request to ${path} failed (${response.status}).`;
}

async function requestJson<T>(
  path: string,
  token: string,
  options: { method?: string; body?: unknown } = {},
): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: options.method ?? "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      ...(options.body === undefined
        ? {}
        : { "Content-Type": "application/json" }),
    },
    body:
      options.body === undefined ? undefined : JSON.stringify(options.body),
  });
  if (response.status === 401) {
    throw new Error("Session expired. Sign in again.");
  }
  if (!response.ok) {
    throw new Error(await errorMessage(response, path));
  }
  if (response.status === 204) {
    return undefined as T;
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
    throw new Error("Sign in failed. Check the local password.");
  }
  const body = (await response.json()) as { token: string };
  return body.token;
}

export function listProjects(token: string): Promise<Project[]> {
  return requestJson<Project[]>("/projects", token);
}

export function createProject(
  token: string,
  payload: ProjectCreateInput,
): Promise<Project> {
  return requestJson<Project>("/projects", token, {
    method: "POST",
    body: payload,
  });
}

export function updateProject(
  token: string,
  projectId: string,
  payload: ProjectUpdateInput,
): Promise<Project> {
  return requestJson<Project>(
    `/projects/${encodeURIComponent(projectId)}`,
    token,
    { method: "PATCH", body: payload },
  );
}

export function checkProjectRepo(
  token: string,
  projectId: string,
): Promise<RepoCheckResult> {
  return requestJson<RepoCheckResult>(
    `/projects/${encodeURIComponent(projectId)}/check-repo`,
    token,
    { method: "POST" },
  );
}
export function startGithubInstall(
  token: string,
  projectId: string,
): Promise<{ url: string }> {
  return requestJson<{ url: string }>(
    `/projects/${encodeURIComponent(projectId)}/github/install`,
    token,
    { method: "POST" },
  );
}

export function disconnectGithub(
  token: string,
  projectId: string,
): Promise<Project> {
  return requestJson<Project>(
    `/projects/${encodeURIComponent(projectId)}/github/disconnect`,
    token,
    { method: "POST" },
  );
}

function projectQuery(projectId: string): string {
  return `project_id=${encodeURIComponent(projectId)}`;
}

export function listRuntimeLogs(
  token: string,
  projectId: string,
  limit = 100,
): Promise<RuntimeLog[]> {
  return requestJson<RuntimeLog[]>(
    `/projects/${encodeURIComponent(projectId)}/runtime-logs?limit=${limit}`,
    token,
  );
}

export function listAlerts(token: string, projectId: string): Promise<Alert[]> {
  return requestJson<Alert[]>(`/alerts?${projectQuery(projectId)}`, token);
}

export function listSnapshots(
  token: string,
  projectId: string,
): Promise<Snapshot[]> {
  return requestJson<Snapshot[]>(`/snapshots?${projectQuery(projectId)}`, token);
}

export function listJournal(
  token: string,
  projectId: string,
): Promise<JournalEntry[]> {
  return requestJson<JournalEntry[]>(
    `/journal?${projectQuery(projectId)}`,
    token,
  );
}

export function listReviews(
  token: string,
  projectId: string,
): Promise<PullRequestReview[]> {
  return requestJson<PullRequestReview[]>(
    `/reviews?${projectQuery(projectId)}`,
    token,
  );
}

export function listReports(
  token: string,
  projectId: string,
): Promise<Report[]> {
  return requestJson<Report[]>(`/reports?${projectQuery(projectId)}`, token);
}

export function acknowledgeReport(
  token: string,
  projectId: string,
  reportId: string,
): Promise<{ id: string; acknowledged_by: string }> {
  return requestJson(
    `/reports/${encodeURIComponent(reportId)}/acknowledge?${projectQuery(projectId)}`,
    token,
    { method: "POST" },
  );
}

export function listBans(token: string, projectId: string): Promise<Ban[]> {
  return requestJson<Ban[]>(
    `/enforcement/bans?${projectQuery(projectId)}`,
    token,
  );
}

export function manualBan(
  token: string,
  projectId: string,
  ip: string,
  reason: string,
  durationMinutes = 15,
): Promise<{ id: string; ip: string; status: string }> {
  return requestJson("/enforcement/bans", token, {
    method: "POST",
    body: {
      project_id: projectId,
      ip,
      reason,
      duration_minutes: durationMinutes,
    },
  });
}

export function revokeBan(
  token: string,
  projectId: string,
  banId: string,
): Promise<{ id: string; status: string }> {
  return requestJson(
    `/enforcement/bans/${encodeURIComponent(banId)}/revoke?${projectQuery(projectId)}`,
    token,
    { method: "POST" },
  );
}

export function listAllowlist(
  token: string,
  projectId: string,
): Promise<AllowlistEntry[]> {
  return requestJson<AllowlistEntry[]>(
    `/enforcement/allowlist?${projectQuery(projectId)}`,
    token,
  );
}

export function addAllowlist(
  token: string,
  projectId: string,
  ip: string,
  note: string,
): Promise<{ ip: string; status: string }> {
  return requestJson("/enforcement/allowlist", token, {
    method: "POST",
    body: { project_id: projectId, ip, note },
  });
}

export function removeAllowlist(
  token: string,
  projectId: string,
  ip: string,
): Promise<{ ip: string; status: string }> {
  return requestJson(
    `/enforcement/allowlist/${encodeURIComponent(ip)}?${projectQuery(projectId)}`,
    token,
    { method: "DELETE" },
  );
}

export function listMemoryChunks(
  token: string,
  projectId: string,
): Promise<MemoryChunk[]> {
  return requestJson<MemoryChunk[]>(
    `/memory/kb?${projectQuery(projectId)}`,
    token,
  );
}

export function addMemoryNote(
  token: string,
  projectId: string,
  title: string,
  text: string,
): Promise<{ id: string }> {
  return requestJson("/memory/kb", token, {
    method: "POST",
    body: {
      project_id: projectId,
      source: "note",
      title,
      text,
    },
  });
}
