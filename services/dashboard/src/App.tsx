import { useEffect, useState } from "react";
import { Badge } from "@astryxdesign/core/Badge";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Heading } from "@astryxdesign/core/Heading";
import { Stack } from "@astryxdesign/core/Stack";
import { Text } from "@astryxdesign/core/Text";

import {
  checkProjectRepo,
  createProject,
  disconnectGithub,
  listProjects,
  login,
  startGithubInstall,
  updateProject,
  type Project,
  type ProjectCreateInput,
  type ProjectUpdateInput,
} from "./api";
import { ProjectDetail } from "./ProjectDetail";
import { supabase, supabaseConfigured } from "./supabase";

const TOKEN_KEY = "cyberguardian.dashboard.token";
const LEGACY_TOKEN_KEY = "cyberguardian.admin.token";

interface ProjectFormState {
  name: string;
  repo: string;
  siteUrl: string;
  vercelProjectId: string;
  vercelTeamId: string;
  vercelToken: string;
}

const EMPTY_FORM: ProjectFormState = {
  name: "",
  repo: "",
  siteUrl: "",
  vercelProjectId: "",
  vercelTeamId: "",
  vercelToken: "",
};

function projectToForm(project: Project): ProjectFormState {
  return {
    name: project.name,
    repo: project.repo ?? "",
    siteUrl: project.site_url ?? "",
    vercelProjectId: project.vercel_project_id ?? "",
    vercelTeamId: project.vercel_team_id ?? "",
    vercelToken: "",
  };
}

function clean(value: string): string | undefined {
  const trimmed = value.trim();
  return trimmed ? trimmed : undefined;
}

function errorText(caught: unknown): string {
  return caught instanceof Error ? caught.message : "Unknown error";
}

export default function App() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [token, setToken] = useState<string | null>(
    () =>
      localStorage.getItem(TOKEN_KEY) ??
      localStorage.getItem(LEGACY_TOKEN_KEY),
  );
  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [createForm, setCreateForm] = useState<ProjectFormState>(EMPTY_FORM);
  const [editForm, setEditForm] = useState<ProjectFormState>(EMPTY_FORM);
  const [showCreate, setShowCreate] = useState(false);
  const [editing, setEditing] = useState(false);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [githubBusy, setGithubBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const selectedProject = projects.find((item) => item.id === selectedId) ?? null;

  async function loadProjects(tokenToUse: string) {
    setLoading(true);
    setError(null);
    try {
      const rows = await listProjects(tokenToUse);
      setProjects(rows);
      return rows;
    } catch (caught) {
      setError(errorText(caught));
      return [];
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (token) {
      void loadProjects(token);
    }
  }, [token]);

  useEffect(() => {
    if (!projects.length) return;
    const params = new URLSearchParams(window.location.search);
    const projectId = params.get("project");
    const github = params.get("github");
    if (!projectId && !github) return;
    if (projectId) {
      const project = projects.find((item) => item.id === projectId);
      if (project) {
        setSelectedId(project.id);
        setEditForm(projectToForm(project));
        setEditing(false);
      }
    }
    if (github === "connected") {
      setNotice(
        "GitHub App connected. Webhooks will trigger reviews for new pull requests.",
      );
    } else if (github === "pending") {
      setNotice("GitHub App installation is pending approval.");
    }
    window.history.replaceState({}, "", window.location.pathname);
  }, [projects]);

  async function onSignIn(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    try {
      let nextToken: string | undefined;
      if (supabaseConfigured && supabase) {
        const { data, error: authError } =
          await supabase.auth.signInWithPassword({ email, password });
        if (authError || !data.session) {
          throw new Error(authError?.message ?? "Supabase sign in failed.");
        }
        nextToken = data.session.access_token;
      } else {
        nextToken = await login(password);
      }
      localStorage.setItem(TOKEN_KEY, nextToken);
      localStorage.removeItem(LEGACY_TOKEN_KEY);
      setPassword("");
      setProjects([]);
      setSelectedId(null);
      setToken(nextToken);
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  function signOut() {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(LEGACY_TOKEN_KEY);
    if (supabaseConfigured && supabase) {
      void supabase.auth.signOut();
    }
    setToken(null);
    setProjects([]);
    setSelectedId(null);
    setShowCreate(false);
    setEditing(false);
    setError(null);
    setNotice(null);
  }

  function openProject(projectId: string) {
    const project = projects.find((item) => item.id === projectId);
    if (project) {
      setEditForm(projectToForm(project));
    }
    setSelectedId(projectId);
    setEditing(false);
    setError(null);
    setNotice(null);
  }

  async function onCreateProject(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const payload: ProjectCreateInput = {
        name: createForm.name.trim(),
        repo: createForm.repo.trim(),
        site_url: clean(createForm.siteUrl),
        vercel_project_id: clean(createForm.vercelProjectId),
        vercel_team_id: clean(createForm.vercelTeamId),
        vercel_token: clean(createForm.vercelToken),
      };
      const created = await createProject(token, payload);
      setCreateForm(EMPTY_FORM);
      setShowCreate(false);
      const rows = await loadProjects(token);
      const next = rows.find((item) => item.id === created.id) ?? created;
      setEditForm(projectToForm(next));
      setSelectedId(created.id);
      setNotice("Project created. Install the GitHub App to connect the repository.");
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setSaving(false);
    }
  }

  async function onSaveProject(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token || !selectedProject) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const payload: ProjectUpdateInput = {
        name: editForm.name.trim(),
        repo: editForm.repo.trim(),
        site_url: editForm.siteUrl.trim() || null,
        vercel_project_id: editForm.vercelProjectId.trim() || null,
        vercel_team_id: editForm.vercelTeamId.trim() || null,
      };
      const vercelToken = clean(editForm.vercelToken);
      if (vercelToken) payload.vercel_token = vercelToken;
      const updated = await updateProject(token, selectedProject.id, payload);
      setProjects((rows) =>
        rows.map((row) => (row.id === updated.id ? updated : row)),
      );
      setEditForm(projectToForm(updated));
      setEditing(false);
      setNotice("Project saved.");
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setSaving(false);
    }
  }

  async function onCheckRepo() {
    if (!token || !selectedProject) return;
    setError(null);
    setNotice(null);
    try {
      const result = await checkProjectRepo(token, selectedProject.id);
      if (!result.ok) {
        setError(result.error ?? "Repository check failed.");
      } else {
        setNotice("Repository connection is reachable.");
      }
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  async function onInstallGithub() {
    if (!token || !selectedProject) return;
    setGithubBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await startGithubInstall(token, selectedProject.id);
      window.location.assign(result.url);
    } catch (caught) {
      setError(errorText(caught));
      setGithubBusy(false);
    }
  }

  async function onDisconnectGithub() {
    if (!token || !selectedProject) return;
    setGithubBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await disconnectGithub(token, selectedProject.id);
      setProjects((rows) =>
        rows.map((row) => (row.id === updated.id ? updated : row)),
      );
      setEditForm(projectToForm(updated));
      setNotice("GitHub App disconnected from this project.");
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setGithubBusy(false);
    }
  }

  function renderProjectForm(
    form: ProjectFormState,
    setForm: (next: ProjectFormState) => void,
    mode: "create" | "edit",
  ) {
    return (
      <form className="project-form" onSubmit={mode === "create" ? onCreateProject : onSaveProject}>
        <Stack gap={3}>
          <Stack gap={1}>
            <label htmlFor={`${mode}-name`}>Project name</label>
            <input
              id={`${mode}-name`}
              value={form.name}
              onChange={(event) => setForm({ ...form, name: event.target.value })}
              placeholder="Demo shop"
              required
            />
          </Stack>
          <Stack gap={1}>
            <label htmlFor={`${mode}-repo`}>GitHub repository</label>
            <input
              id={`${mode}-repo`}
              value={form.repo}
              onChange={(event) => setForm({ ...form, repo: event.target.value })}
              placeholder="owner/name"
              required
            />
          </Stack>
          <Stack gap={1}>
            <label htmlFor={`${mode}-site-url`}>Site URL (optional)</label>
            <input
              id={`${mode}-site-url`}
              value={form.siteUrl}
              onChange={(event) =>
                setForm({ ...form, siteUrl: event.target.value })
              }
              placeholder="https://app.example.com"
            />
          </Stack>
          <Stack gap={1}>
            <label htmlFor={`${mode}-vercel-project`}>
              Vercel project ID (optional)
            </label>
            <input
              id={`${mode}-vercel-project`}
              value={form.vercelProjectId}
              onChange={(event) =>
                setForm({ ...form, vercelProjectId: event.target.value })
              }
              placeholder="prj_..."
            />
          </Stack>
          <Stack gap={1}>
            <label htmlFor={`${mode}-vercel-team`}>
              Vercel team ID (optional)
            </label>
            <input
              id={`${mode}-vercel-team`}
              value={form.vercelTeamId}
              onChange={(event) =>
                setForm({ ...form, vercelTeamId: event.target.value })
              }
              placeholder="team_..."
            />
          </Stack>
          <Stack gap={1}>
            <label htmlFor={`${mode}-vercel-token`}>
              Vercel token {mode === "edit" ? "(leave blank to keep)" : "(required with Vercel project ID)"}
            </label>
            <input
              id={`${mode}-vercel-token`}
              type="password"
              value={form.vercelToken}
              onChange={(event) =>
                setForm({ ...form, vercelToken: event.target.value })
              }
              placeholder={mode === "edit" ? "unchanged" : "vercel token"}
              autoComplete="off"
            />
          </Stack>
          <Text color="secondary">
            {mode === "create"
              ? "After creating the project, install the GitHub App from the project workspace."
              : "Changing the repository disconnects the current GitHub App mapping."}
          </Text>
          <Text color="secondary">
            Vercel tokens are encrypted at rest, write-only, and never shown again.
          </Text>
          <Stack direction="horizontal" gap={2}>
            <Button
              type="submit"
              variant="primary"
              label={saving ? "Saving..." : mode === "create" ? "Add project" : "Save changes"}
              isDisabled={saving}
            />
            <Button
              variant="secondary"
              label="Cancel"
              onClick={() => {
                if (mode === "create") {
                  setShowCreate(false);
                  setCreateForm(EMPTY_FORM);
                } else if (selectedProject) {
                  setEditForm(projectToForm(selectedProject));
                  setEditing(false);
                }
              }}
            />
          </Stack>
        </Stack>
      </form>
    );
  }

  return (
    <main className="app-shell">
      <Stack gap={4}>
        <Stack direction="horizontal" hAlign="between" vAlign="center">
          <Stack gap={1}>
            <Heading level={1}>CyberGuardian</Heading>
            <Text color="secondary">
              Project workspaces for shift-left reviews, runtime monitoring, reports, and enforcement.
            </Text>
          </Stack>
          {token ? (
            <Button label="Sign out" variant="secondary" onClick={signOut} />
          ) : null}
        </Stack>

        {error ? <Text className="error-text">{error}</Text> : null}
        {notice ? <Text className="notice-text">{notice}</Text> : null}

        {!token ? (
          <Card padding={4}>
            <form onSubmit={onSignIn} className="login-form">
              <Stack gap={3}>
                <Heading level={2}>Sign in</Heading>
                {supabaseConfigured ? (
                  <Stack gap={1}>
                    <label htmlFor="signin-email">Email</label>
                    <input
                      id="signin-email"
                      type="email"
                      value={email}
                      onChange={(event) => setEmail(event.target.value)}
                      autoComplete="username"
                      required
                    />
                  </Stack>
                ) : null}
                <Stack gap={1}>
                  <label htmlFor="signin-password">Password</label>
                  <input
                    id="signin-password"
                    type="password"
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    autoComplete="current-password"
                    required
                  />
                </Stack>
                <Button type="submit" variant="primary" label="Sign in" />
              </Stack>
            </form>
          </Card>
        ) : selectedProject ? (
          <Stack gap={4}>
            <Stack direction="horizontal" hAlign="between" vAlign="center">
              <Button
                variant="secondary"
                label="Back to projects"
                onClick={() => {
                  setSelectedId(null);
                  setEditing(false);
                  setError(null);
                  setNotice(null);
                }}
              />
              <Button
                variant="secondary"
                label={editing ? "Close editor" : "Edit project"}
                onClick={() => {
                  setEditForm(projectToForm(selectedProject));
                  setEditing((value) => !value);
                  setNotice(null);
                }}
              />
            </Stack>

            <Stack gap={2}>
              <Stack direction="horizontal" hAlign="between" vAlign="center">
                <Heading level={2}>{selectedProject.name}</Heading>
                <Badge
                  variant={selectedProject.telemetry_configured ? "neutral" : "error"}
                  label={
                    selectedProject.telemetry_configured
                      ? "Vercel telemetry connected"
                      : "Vercel not configured"
                  }
                />
              </Stack>
              <Card padding={4}>
                <Stack gap={2}>
                  <Text>
                    GitHub: {selectedProject.repo ?? "not connected"}
                  </Text>
                  <Text color="secondary">
                    {selectedProject.github_connected
                      ? "GitHub App connected"
                      : selectedProject.github_installed
                        ? "GitHub App installed but not connected"
                        : "GitHub App not installed"}
                  </Text>
                  {selectedProject.github_error ? (
                    <Text color="secondary">
                      GitHub connection: {selectedProject.github_error}
                    </Text>
                  ) : null}
                  <Text color="secondary">
                    Site: {selectedProject.site_url ?? "not set"}
                    {selectedProject.vercel_project_id
                      ? ` · Vercel ${selectedProject.vercel_project_id}`
                      : ""}
                    {selectedProject.vercel_team_id
                      ? ` / ${selectedProject.vercel_team_id}`
                      : ""}
                  </Text>
                  <Text color="secondary">
                    Logs retained {selectedProject.log_retention_days} days
                    {selectedProject.telemetry_last_pulled_at
                      ? ` · last pulled ${new Date(selectedProject.telemetry_last_pulled_at).toISOString()}`
                      : " · no telemetry pulled yet"}
                  </Text>
                  {selectedProject.telemetry_last_error ? (
                    <Text className="error-text">
                      Telemetry error: {selectedProject.telemetry_last_error}
                    </Text>
                  ) : null}
                  <Stack direction="horizontal" gap={2}>
                    {selectedProject.repo ? (
                      <Button
                        variant="primary"
                        label={
                          selectedProject.github_installed
                            ? "Manage GitHub App"
                            : "Install GitHub App"
                        }
                        onClick={() => void onInstallGithub()}
                        isDisabled={githubBusy}
                      />
                    ) : null}
                    {selectedProject.github_installed ||
                    selectedProject.github_connected ? (
                      <Button
                        variant="secondary"
                        label="Disconnect GitHub App"
                        onClick={() => void onDisconnectGithub()}
                        isDisabled={githubBusy}
                      />
                    ) : null}
                    <Button
                      variant="secondary"
                      label="Check repository"
                      onClick={() => void onCheckRepo()}
                    />
                  </Stack>
                </Stack>
              </Card>
            </Stack>

            {editing ? (
              <Card padding={4}>
                <Stack gap={3}>
                  <Heading level={3}>Edit project</Heading>
                  {renderProjectForm(editForm, setEditForm, "edit")}
                </Stack>
              </Card>
            ) : null}

            {token ? <ProjectDetail token={token} project={selectedProject} /> : null}
          </Stack>
        ) : (
          <Stack gap={4}>
            <Stack direction="horizontal" hAlign="between" vAlign="center">
              <Heading level={2}>Projects</Heading>
              <Button
                variant="primary"
                label={showCreate ? "Close" : "Add project"}
                onClick={() => {
                  setShowCreate((value) => !value);
                  setError(null);
                }}
              />
            </Stack>

            {showCreate ? (
              <Card padding={4}>
                <Stack gap={3}>
                  <Heading level={3}>Add project</Heading>
                  {renderProjectForm(createForm, setCreateForm, "create")}
                </Stack>
              </Card>
            ) : null}

            {loading ? <Text>Loading projects...</Text> : null}
            {!loading && projects.length === 0 && !showCreate ? (
              <Card padding={4}>
                <Stack gap={2}>
                  <Text>No projects yet.</Text>
                  <Text color="secondary">
                    Add a project with a GitHub repository and optional Vercel site configuration, then install the GitHub App from the project workspace.
                  </Text>
                </Stack>
              </Card>
            ) : null}

            {projects.map((project) => (
              <Card key={project.id} padding={4}>
                <Stack gap={2}>
                  <Stack direction="horizontal" hAlign="between" vAlign="center">
                    <Heading level={3}>{project.name}</Heading>
                    <Badge
                      variant={project.telemetry_configured ? "neutral" : "error"}
                      label={project.telemetry_configured ? "Telemetry on" : "Telemetry off"}
                    />
                  </Stack>
                  <Text>{project.repo ?? "No repository"}</Text>
                  <Text color="secondary">
                    {project.github_connected
                      ? "GitHub App connected"
                      : "GitHub App not connected"}
                  </Text>
                  <Text color="secondary">
                    {project.site_url ?? "No site URL"}
                    {project.vercel_project_id ? ` · Vercel ${project.vercel_project_id}` : ""}
                  </Text>
                  <Stack direction="horizontal" gap={2}>
                    <Button
                      variant="primary"
                      label="Open project"
                      onClick={() => openProject(project.id)}
                    />
                  </Stack>
                </Stack>
              </Card>
            ))}
          </Stack>
        )}
      </Stack>
    </main>
  );
}
