from __future__ import annotations

import urllib.parse
from datetime import datetime, timezone
from typing import Any

from .api import ApiClient
from .settings import Settings
from .vercel import VercelClient

MARKER_PREFIX = "cyberguardian:v1:"
PASS_THROUGH_FIELDS = (
    "firewallEnabled",
    "managedRules",
    "crs",
    "rules",
    "rulesets",
    "botIdEnabled",
    "logHeaders",
)


def _parse_dt(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _is_active(ban: dict[str, Any], now: datetime) -> bool:
    if ban.get("revoked_at"):
        return False
    expires_at = _parse_dt(ban.get("expires_at"))
    return expires_at is not None and expires_at > now


def _is_owned(rule: dict[str, Any]) -> bool:
    return str(rule.get("notes") or "").startswith(MARKER_PREFIX)


def _marker(ban_id: str) -> str:
    return f"{MARKER_PREFIX}{ban_id}"


def _signatures(rules: list[dict[str, Any]]) -> set[tuple[str, str, str, str]]:
    return {
        (
            str(rule.get("ip") or ""),
            str(rule.get("hostname") or ""),
            str(rule.get("action") or ""),
            str(rule.get("notes") or ""),
        )
        for rule in rules
    }


def _hostname_for(project: dict[str, Any]) -> str:
    site_url = str(project.get("site_url") or "")
    hostname = urllib.parse.urlsplit(site_url).hostname
    if not hostname:
        raise ValueError(
            "project site_url is required to create Vercel IP block rules"
        )
    return hostname


def _latest_active_by_ip(
    bans: list[dict[str, Any]], now: datetime
) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for ban in bans:
        if not _is_active(ban, now):
            continue
        ip = str(ban.get("ip") or "")
        if not ip:
            continue
        current = latest.get(ip)
        if current is None:
            latest[ip] = ban
            continue
        ban_key = (_parse_dt(ban.get("created_at")) or now, str(ban.get("id")))
        current_key = (
            _parse_dt(current.get("created_at")) or now,
            str(current.get("id")),
        )
        if ban_key > current_key:
            latest[ip] = ban
    return latest


def _sync_updates(
    api: ApiClient, project_id: str, updates: list[dict[str, Any]]
) -> None:
    for offset in range(0, len(updates), 1000):
        api.sync_bans(project_id, updates[offset : offset + 1000])


def _failure_updates(
    bans: list[dict[str, Any]], now: datetime, error: str
) -> list[dict[str, Any]]:
    updates: list[dict[str, Any]] = []
    for ban in bans:
        active = _is_active(ban, now)
        state = str(ban.get("sync_state") or "")
        if active and state == "applied":
            continue
        if not active and state == "removed":
            continue
        updates.append(
            {
                "ban_id": str(ban.get("id") or ""),
                "sync_state": "failed",
                "vercel_rule_id": ban.get("vercel_rule_id"),
                "sync_error": error[:1000],
            }
        )
    return updates


def sync_project_bans(
    settings: Settings,
    api: ApiClient,
    client: VercelClient,
    project: dict[str, Any],
    bans: list[dict[str, Any]],
    *,
    now: datetime | None = None,
) -> list[str]:
    now = now or datetime.now(timezone.utc)
    project_id = str(project.get("id") or "")
    errors: list[str] = []
    if not project_id or not bans:
        return errors

    try:
        hostname = _hostname_for(project)
        current = client.get_firewall_config(
            str(project["vercel_project_id"]), project.get("vercel_team_id")
        )
        current_ips = [
            rule for rule in (current.get("ips") or []) if isinstance(rule, dict)
        ]
        unrelated = [rule for rule in current_ips if not _is_owned(rule)]
        owned = [rule for rule in current_ips if _is_owned(rule)]
        latest = _latest_active_by_ip(bans, now)
        desired = [
            {
                "hostname": hostname,
                "ip": ip,
                "action": "deny",
                "notes": _marker(str(ban["id"])),
            }
            for ip, ban in sorted(latest.items())
        ]
        if len(unrelated) + len(desired) > settings.max_ip_blocks:
            message = (
                "Vercel IP block limit exceeded "
                f"({len(unrelated) + len(desired)} > {settings.max_ip_blocks})"
            )
            errors.append(f"{project_id}: {message}")
            updates = _failure_updates(bans, now, message)
            if updates:
                _sync_updates(api, project_id, updates)
            return errors

        needs_put = _signatures(owned) != _signatures(desired)
        resulting_ips = current_ips
        if needs_put:
            config: dict[str, Any] = {
                key: current[key]
                for key in PASS_THROUGH_FIELDS
                if key in current
            }
            config["firewallEnabled"] = bool(
                current.get("firewallEnabled", True)
            )
            config["ips"] = [*unrelated, *desired]
            response = client.put_firewall_config(
                str(project["vercel_project_id"]),
                project.get("vercel_team_id"),
                config,
            )
            if isinstance(response.get("ips"), list):
                resulting_ips = [
                    rule
                    for rule in response["ips"]
                    if isinstance(rule, dict)
                ]
            else:
                try:
                    refreshed = client.get_firewall_config(
                        str(project["vercel_project_id"]),
                        project.get("vercel_team_id"),
                    )
                    if isinstance(refreshed.get("ips"), list):
                        resulting_ips = [
                            rule
                            for rule in refreshed["ips"]
                            if isinstance(rule, dict)
                        ]
                except Exception:  # noqa: BLE001 - PUT already succeeded
                    resulting_ips = []

        rule_ids = {
            str(rule.get("notes") or ""): rule.get("id")
            for rule in resulting_ips
            if _is_owned(rule)
        }
        updates: list[dict[str, Any]] = []
        for ban in bans:
            ban_id = str(ban.get("id") or "")
            if not ban_id:
                continue
            if _is_active(ban, now):
                ip = str(ban.get("ip") or "")
                selected = latest.get(ip)
                marker = _marker(str(selected["id"])) if selected else ""
                updates.append(
                    {
                        "ban_id": ban_id,
                        "sync_state": "applied",
                        "vercel_rule_id": rule_ids.get(marker),
                        "sync_error": None,
                    }
                )
            else:
                updates.append(
                    {
                        "ban_id": ban_id,
                        "sync_state": "removed",
                        "vercel_rule_id": None,
                        "sync_error": None,
                    }
                )
        if updates:
            _sync_updates(api, project_id, updates)
    except Exception as exc:  # noqa: BLE001 - isolate per-project failures
        message = str(exc)[:1000] or exc.__class__.__name__
        errors.append(f"{project_id}: ban sync failed: {message}")
        updates = _failure_updates(bans, now, message)
        if updates:
            try:
                _sync_updates(api, project_id, updates)
            except Exception as sync_exc:  # noqa: BLE001
                errors.append(
                    f"{project_id}: ban status update failed: {sync_exc}"
                )
    return errors
