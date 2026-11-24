import { useEffect, useState } from "react";
import { Badge } from "@astryxdesign/core/Badge";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Heading } from "@astryxdesign/core/Heading";
import { Stack } from "@astryxdesign/core/Stack";
import { Text } from "@astryxdesign/core/Text";

import {
  acknowledgeReport,
  addAllowlist,
  addConnection,
  checkConnection,
  listAlerts,
  listAllowlist,
  listBans,
  listConnections,
  listJournal,
  listMemoryChunks,
  listReports,
  listReviews,
  listSnapshots,
  login,
  manualBan,
  removeAllowlist,
  removeConnection,
  revokeBan,
  type Alert,
  type AllowlistEntry,
  type Ban,
  type JournalEntry,
  type MemoryChunk,
  type PullRequestReview,
  type RepoConnection,
  type Report,
  type Snapshot,
} from "./api";
import { supabase, supabaseConfigured } from "./supabase";

const TOKEN_KEY = "cyberguardian.admin.token";

export default function App() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [token, setToken] = useState<string | null>(() =>
    localStorage.getItem(TOKEN_KEY),
  );
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [reports, setReports] = useState<Report[]>([]);
  const [snapshots, setSnapshots] = useState<Snapshot[]>([]);
  const [journal, setJournal] = useState<JournalEntry[]>([]);
  const [connections, setConnections] = useState<RepoConnection[]>([]);
  const [reviews, setReviews] = useState<PullRequestReview[]>([]);
  const [bans, setBans] = useState<Ban[]>([]);
  const [allowlist, setAllowlist] = useState<AllowlistEntry[]>([]);
  const [memoryChunks, setMemoryChunks] = useState<MemoryChunk[]>([]);
  const [repoInput, setRepoInput] = useState("");
  const [repoTokenInput, setRepoTokenInput] = useState("");
  const [banIp, setBanIp] = useState("");
  const [banReason, setBanReason] = useState("");
  const [allowIp, setAllowIp] = useState("");
  const [allowNote, setAllowNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function load(tokenToUse: string) {
    setLoading(true);
    setError(null);
    try {
      const [
        nextAlerts,
        nextReports,
        nextSnapshots,
        nextJournal,
        nextConnections,
        nextReviews,
        nextBans,
        nextAllowlist,
        nextMemory,
      ] = await Promise.all([
        listAlerts(tokenToUse),
        listReports(tokenToUse),
        listSnapshots(tokenToUse),
        listJournal(tokenToUse),
        listConnections(tokenToUse),
        listReviews(tokenToUse),
        listBans(tokenToUse),
        listAllowlist(tokenToUse),
        listMemoryChunks(tokenToUse),
      ]);
      setAlerts(nextAlerts);
      setReports(nextReports);
      setSnapshots(nextSnapshots);
      setJournal(nextJournal);
      setConnections(nextConnections);
      setReviews(nextReviews);
      setBans(nextBans);
      setAllowlist(nextAllowlist);
      setMemoryChunks(nextMemory);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unknown error");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (token) {
      void load(token);
    }
  }, [token]);

  async function onSignIn(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    try {
      let nextToken: string | undefined;
      if (supabaseConfigured && supabase) {
        const { data, error: authError } = await supabase.auth.signInWithPassword({
          email,
          password,
        });
        if (authError || !data.session) {
          throw new Error(authError?.message ?? "Supabase sign in failed.");
        }
        nextToken = data.session.access_token;
      } else {
        nextToken = await login(password);
      }
      localStorage.setItem(TOKEN_KEY, nextToken);
      setPassword("");
      setToken(nextToken);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unknown error");
    }
  }

  function signOut() {
    localStorage.removeItem(TOKEN_KEY);
    if (supabaseConfigured && supabase) {
      void supabase.auth.signOut();
    }
    setToken(null);
    setAlerts([]);
    setReports([]);
    setSnapshots([]);
    setJournal([]);
    setConnections([]);
    setReviews([]);
    setBans([]);
    setAllowlist([]);
    setMemoryChunks([]);
    setError(null);
  }

  async function onAcknowledge(reportId: string) {
    if (!token) return;
    try {
      await acknowledgeReport(token, reportId);
      await load(token);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unknown error");
    }
  }

  async function onManualBan(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token) return;
    try {
      await manualBan(token, banIp.trim(), banReason.trim());
      setBanIp("");
      setBanReason("");
      await load(token);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unknown error");
    }
  }

  async function onRevokeBan(banId: string) {
    if (!token) return;
    try {
      await revokeBan(token, banId);
      await load(token);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unknown error");
    }
  }

  async function onAddAllowlist(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token) return;
    try {
      await addAllowlist(token, allowIp.trim(), allowNote.trim());
      setAllowIp("");
      setAllowNote("");
      await load(token);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unknown error");
    }
  }

  async function onRemoveAllowlist(ip: string) {
    if (!token) return;
    try {
      await removeAllowlist(token, ip);
      await load(token);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unknown error");
    }
  }

  async function onConnect(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token) return;
    setError(null);
    try {
      await addConnection(token, repoInput.trim(), repoTokenInput.trim());
      setRepoInput("");
      setRepoTokenInput("");
      await load(token);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unknown error");
    }
  }

  async function onCheck(connectionId: string) {
    if (!token) return;
    try {
      const result = await checkConnection(token, connectionId);
      if (!result.ok) {
        setError(result.error ?? "Connection check failed.");
      }
      await load(token);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unknown error");
    }
  }

  async function onRemove(connectionId: string) {
    if (!token) return;
    try {
      await removeConnection(token, connectionId);
      await load(token);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unknown error");
    }
  }

  return (
    <main className="app-shell">
      <Stack gap={4}>
        <Stack gap={1}>
          <Heading level={1}>CyberGuardian</Heading>
          <Text color="secondary">
            Connected repositories, pull request reviews, alerts, merged code
            snapshots, and the project journal.
          </Text>
        </Stack>

        {error ? <Text className="error-text">{error}</Text> : null}

        {token ? (
          <Stack gap={4}>
            <Stack direction="horizontal" hAlign="between" vAlign="center">
              <Heading level={2}>Overview</Heading>
              <Button label="Sign out" variant="secondary" onClick={signOut} />
            </Stack>
            {loading ? <Text>Loading...</Text> : null}

            <Stack gap={2}>
              <Heading level={3}>Repository connections</Heading>
              <Card padding={4}>
                <form onSubmit={onConnect} className="login-form">
                  <Stack gap={3}>
                    <Text color="secondary">
                      Connect a GitHub repository using a bot account token. Reviews
                      run on the polling interval; the token is encrypted at rest and
                      never shown again.
                    </Text>
                    <label htmlFor="repo">Repository</label>
                    <input
                      id="repo"
                      value={repoInput}
                      onChange={(event) => setRepoInput(event.target.value)}
                      placeholder="owner/name"
                      required
                    />
                    <label htmlFor="repo-token">Bot token</label>
                    <input
                      id="repo-token"
                      type="password"
                      value={repoTokenInput}
                      onChange={(event) => setRepoTokenInput(event.target.value)}
                      placeholder="github_pat_..."
                      autoComplete="off"
                      required
                    />
                    <Button
                      type="submit"
                      variant="primary"
                      label="Connect repository"
                    />
                  </Stack>
                </form>
              </Card>
              {!loading && connections.length === 0 ? (
                <Card padding={4}>
                  <Text>No repositories connected yet.</Text>
                </Card>
              ) : null}
              {connections.map((connection) => (
                <Card key={connection.id} padding={4}>
                  <Stack gap={2}>
                    <Stack direction="horizontal" hAlign="between" vAlign="center">
                      <Heading level={4}>{connection.repo}</Heading>
                      <Badge
                        variant={connection.enabled ? "neutral" : "error"}
                        label={connection.enabled ? "Enabled" : "Paused"}
                      />
                    </Stack>
                    <Text color="secondary">
                      Token {connection.token_hint} · on PR event ·{" "}
                      {connection.last_polled_at
                        ? `last triggered ${new Date(connection.last_polled_at).toISOString()}`
                        : "not triggered yet"}
                    </Text>
                    {connection.last_error ? (
                      <Text className="error-text">{connection.last_error}</Text>
                    ) : null}
                    <Stack direction="horizontal" gap={2}>
                      <Button
                        variant="secondary"
                        label="Check"
                        onClick={() => void onCheck(connection.id)}
                      />
                      <Button
                        variant="secondary"
                        label="Remove"
                        onClick={() => void onRemove(connection.id)}
                      />
                    </Stack>
                  </Stack>
                </Card>
              ))}
            </Stack>

            <Stack gap={2}>
              <Heading level={3}>PR reviews</Heading>
              {!loading && reviews.length === 0 ? (
                <Card padding={4}>
                  <Text>No pull request reviews yet.</Text>
                </Card>
              ) : null}
              {reviews.map((review) => {
                const blocking = review.findings.blocking ?? [];
                const quality = review.findings.quality ?? [];
                return (
                  <Card key={review.id} padding={4}>
                    <Stack gap={2}>
                      <Stack direction="horizontal" hAlign="between" vAlign="center">
                        <Heading level={4}>
                          {review.repo} · PR #{review.pr_number}
                        </Heading>
                        <Badge
                          variant={review.state === "failure" ? "error" : "neutral"}
                          label={`${review.state} · ${review.severity}`}
                        />
                      </Stack>
                      <Text color="secondary">
                        {review.head_sha.slice(0, 10)} · {review.reviewed_functions}{" "}
                        functions reviewed · {blocking.length} security,{" "}
                        {quality.length} quality
                      </Text>
                      {review.comment_url ? (
                        <a href={review.comment_url}>View review comment</a>
                      ) : null}
                    </Stack>
                  </Card>
                );
              })}
            </Stack>

            <Stack gap={2}>
              <Heading level={3}>Alerts</Heading>
              {!loading && alerts.length === 0 ? (
                <Card padding={4}>
                  <Text>No alerts yet.</Text>
                </Card>
              ) : null}
              {alerts.map((alert) => (
                <Card key={alert.id} padding={4}>
                  <Stack gap={2}>
                    <Stack direction="horizontal" hAlign="between" vAlign="center">
                      <Heading level={4}>{alert.predicted_class}</Heading>
                      <Badge
                        variant={alert.auto_banned ? "error" : "neutral"}
                        label={alert.auto_banned ? "Auto banned" : "Alert only"}
                      />
                    </Stack>
                    <Text color="secondary">
                      Source {alert.src_ip} at {new Date(alert.ts).toISOString()}
                    </Text>
                    <Text>
                      Confidence {alert.confidence.toFixed(2)}. Status {alert.status}.
                    </Text>
                  </Stack>
                </Card>
              ))}
            </Stack>

            <Stack gap={2}>
              <Heading level={3}>Reports</Heading>
              {!loading && reports.length === 0 ? (
                <Card padding={4}>
                  <Text>No reports yet. Reports appear only after configured agents return one.</Text>
                </Card>
              ) : null}
              {reports.map((report) => (
                <Card key={report.id} padding={4}>
                  <Stack gap={2}>
                    <Stack direction="horizontal" hAlign="between" vAlign="center">
                      <Heading level={4}>
                        {report.severity ?? "unrated"} · {report.alert_id}
                      </Heading>
                      <Badge
                        variant={report.acknowledged_at ? "neutral" : "error"}
                        label={report.acknowledged_at ? "Acknowledged" : "Open"}
                      />
                    </Stack>
                    {report.hypothesis ? <Text>{report.hypothesis}</Text> : null}
                    {report.suggested_fix ? (
                      <Text color="secondary">Fix: {report.suggested_fix}</Text>
                    ) : null}
                    {!report.acknowledged_at ? (
                      <Button
                        variant="secondary"
                        label="Acknowledge"
                        onClick={() => void onAcknowledge(report.id)}
                      />
                    ) : null}
                  </Stack>
                </Card>
              ))}
            </Stack>

            <Stack gap={2}>
              <Heading level={3}>Enforcement</Heading>
              <Card padding={4}>
                <form onSubmit={onManualBan} className="login-form">
                  <Stack gap={3}>
                    <Heading level={4}>Manual ban (dashboard → API → enforcement)</Heading>
                    <label htmlFor="ban-ip">IP address</label>
                    <input
                      id="ban-ip"
                      value={banIp}
                      onChange={(event) => setBanIp(event.target.value)}
                      placeholder="198.51.100.10"
                      required
                    />
                    <label htmlFor="ban-reason">Reason</label>
                    <input
                      id="ban-reason"
                      value={banReason}
                      onChange={(event) => setBanReason(event.target.value)}
                      placeholder="confirmed lab attack"
                    />
                    <Button type="submit" variant="primary" label="Ban for 15 minutes" />
                  </Stack>
                </form>
              </Card>
              {bans.map((ban) => (
                <Card key={ban.id} padding={4}>
                  <Stack gap={2}>
                    <Stack direction="horizontal" hAlign="between" vAlign="center">
                      <Heading level={4}>{ban.ip}</Heading>
                      <Badge
                        variant={ban.revoked_at ? "neutral" : "error"}
                        label={ban.revoked_at ? "Revoked" : `${ban.source} ban`}
                      />
                    </Stack>
                    <Text color="secondary">
                      Expires {ban.expires_at ? new Date(ban.expires_at).toISOString() : "never"}
                      {ban.reason ? ` · ${ban.reason}` : ""}
                    </Text>
                    {!ban.revoked_at ? (
                      <Button
                        variant="secondary"
                        label="Revoke"
                        onClick={() => void onRevokeBan(ban.id)}
                      />
                    ) : null}
                  </Stack>
                </Card>
              ))}
              <Card padding={4}>
                <form onSubmit={onAddAllowlist} className="login-form">
                  <Stack gap={2}>
                    <Heading level={4}>Allowlist</Heading>
                    <input
                      value={allowIp}
                      onChange={(event) => setAllowIp(event.target.value)}
                      placeholder="IP to allow"
                      required
                    />
                    <input
                      value={allowNote}
                      onChange={(event) => setAllowNote(event.target.value)}
                      placeholder="note"
                    />
                    <Button type="submit" variant="secondary" label="Add to allowlist" />
                  </Stack>
                </form>
              </Card>
              {allowlist.map((entry) => (
                <Card key={entry.ip} padding={4}>
                  <Stack direction="horizontal" hAlign="between" vAlign="center">
                    <Text>
                      {entry.ip}
                      {entry.note ? ` · ${entry.note}` : ""}
                    </Text>
                    <Button
                      variant="secondary"
                      label="Remove"
                      onClick={() => void onRemoveAllowlist(entry.ip)}
                    />
                  </Stack>
                </Card>
              ))}
            </Stack>

            <Stack gap={2}>
              <Heading level={3}>Memory knowledge base</Heading>
              {!loading && memoryChunks.length === 0 ? (
                <Card padding={4}>
                  <Text>No knowledge notes yet.</Text>
                </Card>
              ) : null}
              {memoryChunks.map((chunk) => (
                <Card key={chunk.id} padding={4}>
                  <Stack gap={1}>
                    <Heading level={4}>{chunk.title ?? chunk.id}</Heading>
                    <Text color="secondary">
                      {chunk.source}
                      {chunk.ref_id ? ` · ${chunk.ref_id}` : ""}
                    </Text>
                    <Text>{chunk.text}</Text>
                  </Stack>
                </Card>
              ))}
            </Stack>

            <Stack gap={2}>
              <Heading level={3}>Snapshots</Heading>
              {!loading && snapshots.length === 0 ? (
                <Card padding={4}>
                  <Text>No snapshots yet. Merging to main writes one.</Text>
                </Card>
              ) : null}
              {snapshots.map((snapshot) => {
                const routes = snapshot.data.routes ?? [];
                const findings = snapshot.data.open_findings ?? [];
                const failed =
                  snapshot.override || snapshot.check_result !== "success";
                return (
                  <Card key={snapshot.id} padding={4}>
                    <Stack gap={2}>
                      <Stack direction="horizontal" hAlign="between" vAlign="center">
                        <Heading level={4}>
                          {snapshot.commit_sha.slice(0, 10)}
                        </Heading>
                        <Badge
                          variant={failed ? "error" : "neutral"}
                          label={
                            snapshot.override
                              ? "Override"
                              : (snapshot.check_result ?? "unknown")
                          }
                        />
                      </Stack>
                      <Text color="secondary">
                        {snapshot.repo ? `${snapshot.repo} · ` : ""}
                        {snapshot.author ?? "unknown author"}
                        {snapshot.pr_number ? ` · PR #${snapshot.pr_number}` : ""}
                        {snapshot.merged_at
                          ? ` · ${new Date(snapshot.merged_at).toISOString()}`
                          : ""}
                      </Text>
                      <Text>
                        {routes.length} routes, {findings.length} open findings
                        {snapshot.summary ? `. ${snapshot.summary}` : "."}
                      </Text>
                      {findings.length > 0 ? (
                        <Stack gap={1}>
                          {findings.map((finding, index) => (
                            <Text key={`${finding.file}:${finding.line}:${index}`} color="secondary">
                              {finding.file}:{finding.line} {finding.function} —{" "}
                              {finding.explanation}
                            </Text>
                          ))}
                        </Stack>
                      ) : null}
                    </Stack>
                  </Card>
                );
              })}
            </Stack>

            <Stack gap={2}>
              <Heading level={3}>Journal</Heading>
              {!loading && journal.length === 0 ? (
                <Card padding={4}>
                  <Text>No journal entries yet.</Text>
                </Card>
              ) : null}
              {journal.map((entry) => (
                <Card key={entry.id} padding={4}>
                  <Stack gap={2}>
                    <Stack direction="horizontal" hAlign="between" vAlign="center">
                      <Heading level={4}>{entry.kind}</Heading>
                      <Badge variant="neutral" label={entry.trust_level} />
                    </Stack>
                    <Text color="secondary">
                      {entry.repo ? `${entry.repo} · ` : ""}
                      {entry.author ?? "unknown"}
                      {entry.pr_number ? ` · PR #${entry.pr_number}` : ""} ·{" "}
                      {new Date(entry.created_at).toISOString()}
                    </Text>
                    {entry.body ? <Text>{entry.body}</Text> : null}
                  </Stack>
                </Card>
              ))}
            </Stack>
          </Stack>
        ) : (
          <Card padding={4}>
            <form onSubmit={onSignIn} className="login-form">
              <Stack gap={3}>
                <Heading level={2}>Admin sign in</Heading>
                {supabaseConfigured ? (
                  <>
                    <label htmlFor="admin-email">Admin email</label>
                    <input
                      id="admin-email"
                      type="email"
                      value={email}
                      onChange={(event) => setEmail(event.target.value)}
                      autoComplete="username"
                      required
                    />
                  </>
                ) : null}
                <label htmlFor="admin-password">Admin password</label>
                <input
                  id="admin-password"
                  type="password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  autoComplete="current-password"
                  required
                />
                <Button type="submit" variant="primary" label="Sign in" />
              </Stack>
            </form>
          </Card>
        )}
      </Stack>
    </main>
  );
}
