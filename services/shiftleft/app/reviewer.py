"""Model gateway client for shift-left review.

The model gateway returns a vulnerability candidate. Reviewers only produce
findings; they never act on code.
"""

from __future__ import annotations

import json
import math
import urllib.error
import urllib.request
from typing import Protocol

from .extractor import FunctionUnit
from .gate import Finding

class Reviewer(Protocol):
    def review(self, unit: FunctionUnit) -> Finding | None:
        ...


class ModelAPIReviewer:
    """Reviewer client for the CyberGuardian model gateway."""

    def __init__(
        self,
        base_url: str,
        service_token: str = "",
        timeout: float = 90.0,
    ) -> None:
        if not base_url.strip():
            raise ValueError("model API URL is required")
        if not service_token:
            raise ValueError("service token is required")
        self.base_url = base_url.rstrip("/")
        self.service_token = service_token
        self.timeout = timeout

    def review(self, unit: FunctionUnit) -> Finding | None:
        payload = {
            "file": unit.path,
            "function": unit.qualname,
            "line": unit.lineno,
            "code": unit.source,
        }
        request = urllib.request.Request(
            f"{self.base_url}/v1/left-shift/review",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "X-Service-Token": self.service_token,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(
                f"model API review failed ({exc.code}): {detail}"
            ) from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"model API review failed: {exc.reason}") from exc
        except json.JSONDecodeError as exc:
            raise RuntimeError("model API review returned non-JSON") from exc
        if not isinstance(result, dict) or "finding" not in result:
            raise RuntimeError("model API review returned malformed response")
        finding = result["finding"]
        if finding is None:
            return None
        if not isinstance(finding, dict):
            raise RuntimeError("model API review returned malformed finding")
        try:
            confidence = finding["confidence"]
            if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
                raise TypeError("confidence must be numeric")
            confidence_value = float(confidence)
            if not math.isfinite(confidence_value) or not 0.0 <= confidence_value <= 1.0:
                raise ValueError("confidence must be in [0, 1]")
            line = finding["line"]
            if isinstance(line, bool) or not isinstance(line, int):
                raise TypeError("line must be an integer")
            cwe = finding.get("cwe")
            fix = finding.get("fix")
            return Finding(
                file=str(finding["file"]),
                line=line,
                function=str(finding["function"]),
                cwe=str(cwe) if cwe is not None else None,
                confidence=confidence_value,
                explanation=str(finding["explanation"]),
                fix=str(fix) if fix is not None else None,
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError("model API review returned malformed finding") from exc
