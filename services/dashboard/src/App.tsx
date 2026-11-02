import { useEffect, useState } from "react";
import { Badge } from "@astryxdesign/core/Badge";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Heading } from "@astryxdesign/core/Heading";
import { Stack } from "@astryxdesign/core/Stack";
import { Text } from "@astryxdesign/core/Text";

import { listAlerts, login, type Alert } from "./api";

const TOKEN_KEY = "cyberguardian.admin.token";

export default function App() {
  const [password, setPassword] = useState("");
  const [token, setToken] = useState<string | null>(
    () => localStorage.getItem(TOKEN_KEY),
  );
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function load(tokenToUse: string) {
    setLoading(true);
    setError(null);
    try {
      setAlerts(await listAlerts(tokenToUse));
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
    setError(null);
  }

  return (
    <main className="app-shell">
      <Stack gap={4}>
        <Stack gap={1}>
          <Heading level={1}>CyberGuardian</Heading>
          <Text color="secondary">
            Foundations dashboard. Alerts appear here through the FastAPI.
          </Text>
        </Stack>

        {token ? (
          <Stack gap={3}>
            <Stack direction="horizontal" hAlign="between" vAlign="center">
              <Heading level={2}>Alerts</Heading>
              <Button label="Sign out" variant="secondary" onClick={signOut} />
            </Stack>
                {error ? <Text className="error-text">{error}</Text> : null}
            {loading ? <Text>Loading alerts...</Text> : null}
            {!loading && alerts.length === 0 ? (
              <Card padding={4}>
                <Text>No alerts yet. Post one through the API to see it here.</Text>
              </Card>
            ) : null}
            {alerts.map((alert) => (
              <Card key={alert.id} padding={4}>
                <Stack gap={2}>
                  <Stack
                    direction="horizontal"
                    hAlign="between"
                    vAlign="center"
                  >
                    <Heading level={3}>{alert.predicted_class}</Heading>
                    <Badge
                      variant={alert.auto_banned ? "error" : "neutral"}
                      label={alert.auto_banned ? "Auto banned" : "Alert only"}
                    />
                  </Stack>
                  <Text color="secondary">
                    Source {alert.src_ip} at {new Date(alert.ts).toISOString()}
                  </Text>
                  <Text>
                    Confidence {alert.confidence.toFixed(2)}. Status{" "}
                    {alert.status}.
                  </Text>
                </Stack>
              </Card>
            ))}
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
            {error ? <Text className="error-text">{error}</Text> : null}
                <Button type="submit" variant="primary" label="Sign in" />
              </Stack>
            </form>
          </Card>
        )}
      </Stack>
    </main>
  );
}
