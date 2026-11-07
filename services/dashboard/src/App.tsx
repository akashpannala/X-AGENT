import { useEffect, useState } from "react";
import { Badge } from "@astryxdesign/core/Badge";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Heading } from "@astryxdesign/core/Heading";
import { Stack } from "@astryxdesign/core/Stack";
import { Text } from "@astryxdesign/core/Text";

import {
  listAlerts,
  listJournal,
  listSnapshots,
  login,
  type Alert,
  type JournalEntry,
  type Snapshot,
} from "./api";

const TOKEN_KEY = "cyberguardian.admin.token";

export default function App() {
  const [password, setPassword] = useState("");
  const [token, setToken] = useState<string | null>(() =>
    localStorage.getItem(TOKEN_KEY),
  );
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [snapshots, setSnapshots] = useState<Snapshot[]>([]);
  const [journal, setJournal] = useState<JournalEntry[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function load(tokenToUse: string) {
    setLoading(true);
    setError(null);
    try {
      const [nextAlerts, nextSnapshots, nextJournal] = await Promise.all([
        listAlerts(tokenToUse),
        listSnapshots(tokenToUse),
        listJournal(tokenToUse),
      ]);
      setAlerts(nextAlerts);
      setSnapshots(nextSnapshots);
      setJournal(nextJournal);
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
      const nextToken = await login(password);
      localStorage.setItem(TOKEN_KEY, nextToken);
      setPassword("");
      setToken(nextToken);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unknown error");
    }
  }

  function signOut() {
    localStorage.removeItem(TOKEN_KEY);
    setToken(null);
    setAlerts([]);
    setSnapshots([]);
    setJournal([]);
    setError(null);
  }

  return (
    <main className="app-shell">
      <Stack gap={4}>
        <Stack gap={1}>
          <Heading level={1}>CyberGuardian</Heading>
          <Text color="secondary">
            Alerts, merged code snapshots, and the project journal.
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
