from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


ATTACK_CLASSES = ("sql_injection", "brute_force", "path_traversal", "scanning")


def _request(
    base_url: str,
    method: str,
    path: str,
    *,
    body: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> int:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(
        base_url.rstrip("/") + path,
        data=data,
        headers={"Content-Type": "application/json", **(headers or {})},
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return int(response.status)
    except urllib.error.HTTPError as exc:
        return int(exc.code)


def _headers(run_id: str, label: str, client_ip: str, session: str) -> dict[str, str]:
    return {
        "X-Lab-Run-ID": run_id,
        "X-Lab-Label": label,
        "X-Lab-Client-IP": client_ip,
        "X-Lab-Session": session,
        "User-Agent": "cyberguardian-lab-traffic/0.1",
    }


def _wait(
    path: Path, run_id: str, expected: int, timeout: float = 10.0
) -> list[dict[str, Any]]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if path.exists():
            lines = path.read_text(encoding="utf-8").splitlines()
            rows = [json.loads(line) for line in lines]
            matching = [row for row in rows if row.get("run_id") == run_id]
            if len(matching) >= expected:
                return matching[:expected]
        time.sleep(0.05)
    raise TimeoutError(f"expected {expected} log records for {run_id} in {path}")


def run_attack(
    base_url: str, log_path: Path, attack: str, run_id: str, client_ip: str = "198.51.100.10"
) -> list[dict[str, Any]]:
    headers = _headers(run_id, attack, client_ip, f"session-{run_id}")
    if attack == "sql_injection":
        for index in range(5):
            q = urllib.parse.quote(f"x' OR '1'='1' -- {index}")
            _request(base_url, "GET", f"/search?q={q}", headers=headers)
        return _wait(log_path, run_id, 5)
    if attack == "brute_force":
        for index in range(10):
            _request(
                base_url,
                "POST",
                "/login",
                body={"username": "demo", "password": f"wrong-{index}"},
                headers=headers,
            )
        return _wait(log_path, run_id, 10)
    if attack == "path_traversal":
        for index in range(5):
            _request(
                base_url,
                "GET",
                f"/files/..%2F..%2Fetc%2Fpasswd-{index}",
                headers=headers,
            )
        return _wait(log_path, run_id, 5)
    if attack == "scanning":
        paths = ["/admin", "/api/v1/users", "/.env", "/debug", "/server-status"]
        for path in paths:
            _request(base_url, "GET", path, headers=headers)
        return _wait(log_path, run_id, 5)
    raise ValueError(f"unknown attack class: {attack}")


def run_benign(
    base_url: str,
    log_path: Path,
    run_id: str,
    count: int = 20,
    client_ip: str = "198.51.100.20",
) -> list[dict[str, Any]]:
    headers = _headers(run_id, "benign", client_ip, f"benign-{run_id}")
    actions = [
        ("GET", "/health", None),
        ("GET", "/search?q=hello", None),
        ("POST", "/login", {"username": "demo", "password": "lab-password"}),
        ("GET", "/files/manual.txt", None),
    ]
    for index in range(count):
        method, path, body = actions[index % len(actions)]
        _request(base_url, method, path, body=body, headers=headers)
    return _wait(log_path, run_id, count)


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="cyberguardian-lab-traffic")
    parser.add_argument("--base-url", default="http://127.0.0.1:8200")
    parser.add_argument("--log-path", default="/data/logs/requests.jsonl")
    parser.add_argument(
        "--suite",
        choices=("benign", *ATTACK_CLASSES, "all"),
        default="all",
    )
    parser.add_argument("--run-prefix", default="run")
    args = parser.parse_args(argv)
    base_url = args.base_url
    log_path = Path(args.log_path)
    suites = ("benign", *ATTACK_CLASSES) if args.suite == "all" else (args.suite,)
    for index, suite in enumerate(suites):
        run_id = f"{args.run_prefix}-{suite}-{index}"
        if suite == "benign":
            run_benign(base_url, log_path, run_id)
        else:
            run_attack(base_url, log_path, suite, run_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
