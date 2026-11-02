"""S0 exit check.

Posts a test alert through the API and reads it back. Run it while the compose
stack is up:

    ADMIN_PASSWORD=... SERVICE_TOKEN=... python tests/s0_exit_check.py

Optional: API_BASE (default http://127.0.0.1:18000) and ALERT_ID.
A PASS here shows the data path the dashboard renders. Also open the dashboard
at http://127.0.0.1:5173 for the visual check.
"""

import json
import os
import sys
import urllib.error
import urllib.request

API_BASE = os.environ.get("API_BASE", "http://127.0.0.1:18000").rstrip("/")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
SERVICE_TOKEN = os.environ.get("SERVICE_TOKEN", "")
ALERT_ID = os.environ.get("ALERT_ID", "s0-exit-alert")


def request(method: str, path: str, body: dict | None, headers: dict) -> object:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        f"{API_BASE}{path}",
        data=data,
        method=method,
        headers={"Content-Type": "application/json", **headers},
    )
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.loads(response.read().decode())


def main() -> int:
    if not ADMIN_PASSWORD or not SERVICE_TOKEN:
        print("Set ADMIN_PASSWORD and SERVICE_TOKEN in the environment.")
        return 2

    token = request("POST", "/login", {"password": ADMIN_PASSWORD}, {})["token"]
    request(
        "POST",
        "/alerts",
        {
            "alert_id": ALERT_ID,
            "src_ip": "10.0.0.7",
            "predicted_class": "brute_force",
            "confidence": 0.97,
            "app_version": "s0",
            "status": "alert_posted",
        },
        {"X-Service-Token": SERVICE_TOKEN},
    )
    alerts = request("GET", "/alerts", None, {"Authorization": f"Bearer {token}"})
    match = [alert for alert in alerts if alert["id"] == ALERT_ID]
    if not match:
        print("FAIL: the test alert was not returned by the API")
        return 1
    print(f"PASS: {ALERT_ID} posted and returned by the API")
    return 0


if __name__ == "__main__":
    sys.exit(main())
