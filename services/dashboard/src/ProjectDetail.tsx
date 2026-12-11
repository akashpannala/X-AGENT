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
  addMemoryNote,
  listAlerts,
  listAllowlist,
  listBans,
  listJournal,
  listMemoryChunks,
  listReports,
  listReviews,
  listRuntimeLogs,
  listSnapshots,
  manualBan,
  removeAllowlist,
  revokeBan,
  type Alert,
  type AllowlistEntry,
  type Ban,
  type JournalEntry,
  type MemoryChunk,
  type Project,
  type PullRequestReview,
  type Report,
  type RuntimeLog,
  type Snapshot,
} from "./api";

interface ProjectData {
  logs: RuntimeLog[];
  reviews: PullRequestReview[];
  alerts: Alert[];
  reports: Report[];
  snapshots: Snapshot[];
  journal: JournalEntry[];
  bans: Ban[];
  allowlist: AllowlistEntry[];
  memory: MemoryChunk[];
}

const EMPTY_DATA: ProjectData = {
  logs: [],
  reviews: [],
  alerts: [],
  reports: [],
  snapshots: [],
  journal: [],
  bans: [],
  allowlist: [],
  memory: [],
};

function errorText(caught: unknown): string {
  return caught instanceof Error ? caught.message : "Unknown error";
}

function timestamp(value: string | null): string {
  return value ? new Date(value).toISOString() : "never";
}

function syncLabel(state: string): string {
  if (state === "applied") return "Vercel applied";
  if (state === "removed") return "Vercel removed";
  if (state === "failed") return "Vercel sync failed";
  return "Vercel sync pending";
}

export function ProjectDetail({
  token,
  project,
}: {
  token: string;
  project: Project;
}) {
  const [data, setData] = useState<ProjectData>(EMPTY_DATA);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [banIp, setBanIp] = useState("");
  const [banReason, setBanReason] = useState("");
  const [durationChoice, setDurationChoice] = useState("15");
  const [customDuration, setCustomDuration] = useState("60");
  const [allowIp, setAllowIp] = useState("");
  const [allowNote, setAllowNote] = useState("");
  const [noteTitle, setNoteTitle] = useState("");
  const [noteText, setNoteText] = useState("");

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const [
        logs,
        reviews,
        alerts,
        reports,
        snapshots,
        journal,
        bans,
        allowlist,
        memory,
      ] = await Promise.all([
        listRuntimeLogs(token, project.id, 100),
        listReviews(token, project.id),
        listAlerts(token, project.id),
        listReports(token, project.id),
        listSnapshots(token, project.id),
        listJournal(token, project.id),
        listBans(token, project.id),
        listAllowlist(token, project.id),
        listMemoryChunks(token, project.id),
      ]);
      setData({
        logs,
        reviews,
        alerts,
        reports,
        snapshots,
        journal,
        bans,
        allowlist,
        memory,
      });
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    setData(EMPTY_DATA);
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, project.id]);

  async function run(action: () => Promise<void>, success?: string) {
    setError(null);
    setNotice(null);
    try {
      await action();
      if (success) setNotice(success);
      await load();
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  async function onBan(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const minutes =
      durationChoice === "custom" ? Number(customDuration) : Number(durationChoice);
    if (!Number.isInteger(minutes) || minutes < 1 || minutes > 10080) {
      setError("Ban duration must be 1 to 10080 minutes (7 days).");
      return;
    }
    await run(async () => {
      await manualBan(
        token,
        project.id,
        banIp.trim(),
        banReason.trim(),
        minutes,
      );
      setBanIp("");
      setBanReason("");
    }, "Manual ban recorded.");
  }

  async function onAllow(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await run(async () => {
      await addAllowlist(token, project.id, allowIp.trim(), allowNote.trim());
      setAllowIp("");
      setAllowNote("");
    }, "Allowlist entry saved.");
  }

  async function onAddNote(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await run(async () => {
      await addMemoryNote(token, project.id, noteTitle.trim(), noteText.trim());
      setNoteTitle("");
      setNoteText("");
    }, "Knowledge note saved.");
  }

  const totalLogs = data.logs.length;
  const uniqueIps = new Set(
    data.logs.map((log) => log.src_ip).filter((ip): ip is string => Boolean(ip)),
  ).size;
  const errorLogs = data.logs.filter(
    (log) => (log.status ?? 0) >= 400,
  ).length;
  const errorShare = totalLogs ? (errorLogs / totalLogs) * 100 : 0;
  const pathCounts = new Map<string, number>();
  for (const log of data.logs) {
    const path = log.path ?? "(unknown)";
    pathCounts.set(path, (pathCounts.get(path) ?? 0) + 1);
  }
  const topPaths = [...pathCounts.entries()]
    .sort((left, right) => right[1] - left[1])
    .slice(0, 5);
  const appVersions = [
    ...new Set(data.logs.map((log) => log.app_version).filter(Boolean)),
  ];
  const suggestions = [
    ...data.reports
      .filter((report) => report.suggested_fix)
      .map((report) => ({
        key: `report-${report.id}`,
        source: `Report (${report.severity ?? "unrated"})`,
        text: report.suggested_fix as string,
      })),
    ...data.snapshots.flatMap((snapshot) =>
      (snapshot.data.open_findings ?? []).map((finding, index) => ({
        key: `snapshot-${snapshot.id}-${index}`,
        source: `Open finding ${finding.file}:${finding.line}`,
        text: finding.fix ?? finding.explanation,
      })),
    ),
  ];

  return (
    <Stack gap={4}>
      <Stack direction="horizontal" hAlign="between" vAlign="center">
        <Heading level={3}>Project workspace</Heading>
        <Button
          variant="secondary"
          label={loading ? "Refreshing..." : "Refresh"}
          onClick={() => void load()}
        />
      </Stack>

      {error ? <Text className="error-text">{error}</Text> : null}
      {notice ? <Text className="notice-text">{notice}</Text> : null}

      <div className="workspace-grid">
        <div className="workspace-column">
          <Stack gap={4}>
            <Stack gap={2}>
              <Heading level={4}>Shift-left reviews</Heading>
              {!loading && data.reviews.length === 0 ? (
                <Card padding={4}>
                  <Text>No pull request reviews yet.</Text>
                </Card>
              ) : null}
              {data.reviews.map((review) => {
                const blocking = review.findings.blocking ?? [];
                const quality = review.findings.quality ?? [];
                return (
                  <Card key={review.id} padding={4}>
                    <Stack gap={2}>
                      <Stack direction="horizontal" hAlign="between" vAlign="center">
                        <Heading level={5}>
                          {review.repo} · PR #{review.pr_number}
                        </Heading>
                        <Badge
                          variant={review.state === "failure" ? "error" : "neutral"}
                          label={`${review.state} · ${review.severity}`}
                        />
                      </Stack>
                      <Text color="secondary">
                        {review.head_sha.slice(0, 10)} · {review.reviewed_functions} functions ·{" "}
                        {blocking.length} security · {quality.length} quality
                      </Text>
                      {blocking.map((finding, index) => (
                        <Text key={`blocking-${index}`} className="detail-line">
                          Security: {finding.file}:{finding.line} {finding.function} —{" "}
                          {finding.explanation}
                        </Text>
                      ))}
                      {quality.map((issue, index) => (
                        <Text key={`quality-${index}`} color="secondary" className="detail-line">
                          Quality: {issue.file}:{issue.line} {issue.code} — {issue.message}
                        </Text>
                      ))}
                      {review.comment_url ? (
                        <a href={review.comment_url} target="_blank" rel="noreferrer">
                          View review comment
                        </a>
                      ) : null}
                    </Stack>
                  </Card>
                );
              })}
            </Stack>

            <Stack gap={2}>
              <Heading level={4}>Merged snapshots</Heading>
              {!loading && data.snapshots.length === 0 ? (
                <Card padding={4}>
                  <Text>No merged snapshots yet.</Text>
                </Card>
              ) : null}
              {data.snapshots.map((snapshot) => {
                const routes = snapshot.data.routes ?? [];
                const findings = snapshot.data.open_findings ?? [];
                return (
                  <Card key={snapshot.id} padding={4}>
                    <Stack gap={2}>
                      <Stack direction="horizontal" hAlign="between" vAlign="center">
                        <Heading level={5}>{snapshot.commit_sha.slice(0, 10)}</Heading>
                        <Badge
                          variant={
                            snapshot.override || snapshot.check_result !== "success"
                              ? "error"
                              : "neutral"
                          }
                          label={
                            snapshot.override
                              ? "Override"
                              : (snapshot.check_result ?? "unknown")
                          }
                        />
                      </Stack>
                      <Text color="secondary">
                        {snapshot.repo ?? "unknown repo"} · {snapshot.author ?? "unknown author"}
                        {snapshot.pr_number ? ` · PR #${snapshot.pr_number}` : ""} ·{" "}
                        {timestamp(snapshot.merged_at)}
                      </Text>
                      <Text>
                        {routes.length} routes · {findings.length} open findings
                        {snapshot.summary ? `. ${snapshot.summary}` : "."}
                      </Text>
                    </Stack>
                  </Card>
                );
              })}
            </Stack>

            <Stack gap={2}>
              <Heading level={4}>Journal</Heading>
              {!loading && data.journal.length === 0 ? (
                <Card padding={4}>
                  <Text>No journal entries yet.</Text>
                </Card>
              ) : null}
              {data.journal.map((entry) => (
                <Card key={entry.id} padding={4}>
                  <Stack gap={1}>
                    <Stack direction="horizontal" hAlign="between" vAlign="center">
                      <Heading level={5}>{entry.kind}</Heading>
                      <Badge variant="neutral" label={entry.trust_level} />
                    </Stack>
                    <Text color="secondary">
                      {entry.repo ?? "unknown repo"} · {entry.author ?? "unknown"} ·{" "}
                      {timestamp(entry.created_at)}
                    </Text>
                    {entry.body ? <Text>{entry.body}</Text> : null}
                  </Stack>
                </Card>
              ))}
            </Stack>

            <Stack gap={2}>
              <Heading level={4}>Memory knowledge base</Heading>
              <Card padding={4}>
                <form onSubmit={onAddNote} className="project-form">
                  <Stack gap={2}>
                    <input
                      value={noteTitle}
                      onChange={(event) => setNoteTitle(event.target.value)}
                      placeholder="Note title"
                      required
                    />
                    <textarea
                      value={noteText}
                      onChange={(event) => setNoteText(event.target.value)}
                      placeholder="Project-specific knowledge for report context"
                      rows={3}
                      required
                    />
                    <Button type="submit" variant="secondary" label="Add note" />
                  </Stack>
                </form>
              </Card>
              {data.memory.map((chunk) => (
                <Card key={chunk.id} padding={4}>
                  <Stack gap={1}>
                    <Heading level={5}>{chunk.title ?? chunk.id}</Heading>
                    <Text color="secondary">{chunk.source}</Text>
                    <Text>{chunk.text}</Text>
                  </Stack>
                </Card>
              ))}
            </Stack>
          </Stack>
        </div>

        <div className="workspace-column">
          <Stack gap={4}>
            <Stack gap={2}>
              <Heading level={4}>Runtime logs & metrics</Heading>
              <Card padding={4}>
                <Stack gap={3}>
                  <div className="metric-grid">
                    <div>
                      <Text color="secondary">Logs loaded</Text>
                      <Heading level={4}>{totalLogs}</Heading>
                    </div>
                    <div>
                      <Text color="secondary">Unique source IPs</Text>
                      <Heading level={4}>{uniqueIps}</Heading>
                    </div>
                    <div>
                      <Text color="secondary">4xx/5xx share</Text>
                      <Heading level={4}>{errorShare.toFixed(1)}%</Heading>
                    </div>
                  </div>
                  <Text color="secondary">
                    App versions: {appVersions.length ? appVersions.join(", ") : "none"}
                  </Text>
                  {topPaths.length ? (
                    <Text color="secondary">
                      Top paths:{" "}
                      {topPaths.map(([path, count]) => `${path} (${count})`).join(", ")}
                    </Text>
                  ) : null}
                  {!loading && data.logs.length === 0 ? (
                    <Text>
                      No structured runtime logs collected yet. Configure Vercel and emit app JSON with a trusted client IP.
                    </Text>
                  ) : null}
                  {data.logs.slice(0, 25).map((log) => (
                    <div className="log-row" key={log.id}>
                      <span>{timestamp(log.ts)}</span>
                      <span>{log.src_ip ?? "no-ip"}</span>
                      <span>
                        {log.method ?? ""} {log.path ?? ""}
                      </span>
                      <span>{log.status ?? "-"}</span>
                    </div>
                  ))}
                </Stack>
              </Card>
            </Stack>

            <Stack gap={2}>
              <Heading level={4}>Alerts</Heading>
              {!loading && data.alerts.length === 0 ? (
                <Card padding={4}>
                  <Text>No alerts yet.</Text>
                </Card>
              ) : null}
              {data.alerts.map((alert) => (
                <Card key={alert.id} padding={4}>
                  <Stack gap={2}>
                    <Stack direction="horizontal" hAlign="between" vAlign="center">
                      <Heading level={5}>{alert.predicted_class}</Heading>
                      <Badge
                        variant={alert.auto_banned ? "error" : "neutral"}
                        label={alert.auto_banned ? "Auto banned" : "Alert only"}
                      />
                    </Stack>
                    <Text color="secondary">
                      {alert.src_ip} · {timestamp(alert.ts)} · confidence{" "}
                      {alert.confidence.toFixed(2)}
                    </Text>
                    <Text>
                      Status {alert.status} · version {alert.app_version || "unknown"}
                    </Text>
                    {Object.keys(alert.window).length ? (
                      <Text color="secondary">
                        Window:{" "}
                        {Object.entries(alert.window)
                          .map(([key, value]) => `${key}=${String(value)}`)
                          .join(", ")}
                      </Text>
                    ) : null}
                  </Stack>
                </Card>
              ))}
            </Stack>

            <Stack gap={2}>
              <Heading level={4}>Reports</Heading>
              {!loading && data.reports.length === 0 ? (
                <Card padding={4}>
                  <Text>No reports yet. Reports appear only after configured agents return one.</Text>
                </Card>
              ) : null}
              {data.reports.map((report) => (
                <Card key={report.id} padding={4}>
                  <Stack gap={2}>
                    <Stack direction="horizontal" hAlign="between" vAlign="center">
                      <Heading level={5}>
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
                        onClick={() =>
                          void run(async () => {
                            await acknowledgeReport(token, project.id, report.id);
                          }, "Report acknowledged.")
                        }
                      />
                    ) : null}
                  </Stack>
                </Card>
              ))}
            </Stack>

            <Stack gap={2}>
              <Heading level={4}>Suggestions</Heading>
              {suggestions.length === 0 ? (
                <Card padding={4}>
                  <Text>No suggestions yet from reports or merged findings.</Text>
                </Card>
              ) : (
                suggestions.map((suggestion) => (
                  <Card key={suggestion.key} padding={4}>
                    <Stack gap={1}>
                      <Text color="secondary">{suggestion.source}</Text>
                      <Text>{suggestion.text}</Text>
                    </Stack>
                  </Card>
                ))
              )}
            </Stack>

            <Stack gap={2}>
              <Heading level={4}>Allowlist</Heading>
              <Card padding={4}>
                <form onSubmit={onAllow} className="project-form">
                  <Stack gap={2}>
                    <input
                      value={allowIp}
                      onChange={(event) => setAllowIp(event.target.value)}
                      placeholder="IP to allow"
                      required
                    />
                    <input
                      value={allowNote}
                      onChange={(event) => setAllowNote(event.target.value)}
                      placeholder="Note"
                    />
                    <Button type="submit" variant="secondary" label="Add to allowlist" />
                  </Stack>
                </form>
              </Card>
              {data.allowlist.map((entry) => (
                <Card key={entry.ip} padding={4}>
                  <Stack direction="horizontal" hAlign="between" vAlign="center">
                    <Text>
                      {entry.ip}
                      {entry.note ? ` · ${entry.note}` : ""}
                    </Text>
                    <Button
                      variant="secondary"
                      label="Remove"
                      onClick={() =>
                        void run(async () => {
                          await removeAllowlist(token, project.id, entry.ip);
                        }, "Allowlist entry removed.")
                      }
                    />
                  </Stack>
                </Card>
              ))}
            </Stack>

            <Stack gap={2}>
              <Heading level={4}>Manual bans</Heading>
              <Card padding={4}>
                <form onSubmit={onBan} className="project-form">
                  <Stack gap={2}>
                    <input
                      value={banIp}
                      onChange={(event) => setBanIp(event.target.value)}
                      placeholder="IP address"
                      required
                    />
                    <input
                      value={banReason}
                      onChange={(event) => setBanReason(event.target.value)}
                      placeholder="Reason"
                    />
                    <label htmlFor="ban-duration">Duration</label>
                    <select
                      id="ban-duration"
                      value={durationChoice}
                      onChange={(event) => setDurationChoice(event.target.value)}
                    >
                      <option value="15">15 minutes</option>
                      <option value="30">30 minutes</option>
                      <option value="1440">24 hours</option>
                      <option value="custom">Custom (minutes, max 7 days)</option>
                    </select>
                    {durationChoice === "custom" ? (
                      <input
                        type="number"
                        min={1}
                        max={10080}
                        value={customDuration}
                        onChange={(event) => setCustomDuration(event.target.value)}
                        placeholder="Minutes"
                        required
                      />
                    ) : null}
                    <Button type="submit" variant="primary" label="Ban IP" />
                  </Stack>
                </form>
              </Card>
              {!loading && data.bans.length === 0 ? (
                <Card padding={4}>
                  <Text>No bans yet.</Text>
                </Card>
              ) : null}
              {data.bans.map((ban) => (
                <Card key={ban.id} padding={4}>
                  <Stack gap={2}>
                    <Stack direction="horizontal" hAlign="between" vAlign="center">
                      <Heading level={5}>{ban.ip}</Heading>
                      <Badge
                        variant={
                          ban.revoked_at || ban.sync_state === "failed"
                            ? "error"
                            : "neutral"
                        }
                        label={ban.revoked_at ? "Revoked" : syncLabel(ban.sync_state)}
                      />
                    </Stack>
                    <Text color="secondary">
                      {ban.source} · expires {timestamp(ban.expires_at)}
                      {ban.reason ? ` · ${ban.reason}` : ""}
                    </Text>
                    {ban.sync_error ? (
                      <Text className="error-text">Vercel sync: {ban.sync_error}</Text>
                    ) : null}
                    {!ban.revoked_at ? (
                      <Button
                        variant="secondary"
                        label="Revoke"
                        onClick={() =>
                          void run(async () => {
                            await revokeBan(token, project.id, ban.id);
                          }, "Ban revoked; Vercel sync is pending.")
                        }
                      />
                    ) : null}
                  </Stack>
                </Card>
              ))}
            </Stack>
          </Stack>
        </div>
      </div>
    </Stack>
  );
}
