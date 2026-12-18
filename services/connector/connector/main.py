from __future__ import annotations

import argparse
import sys
import time

from app.reviewer import HttpReviewer, NullReviewer, QwenSoftPromptReviewer, Reviewer

from .api import ApiClient
from .poller import Poller
from .settings import Settings


def build_reviewer(settings: Settings) -> Reviewer:
    if settings.reviewer in {"null", "stub", "zero_shot"}:
        return NullReviewer()
    if settings.reviewer in {"http", "model_api"}:
        return HttpReviewer(
            settings.model_api_url,
            service_token=settings.service_token,
        )
    if settings.reviewer == "qwen":
        return QwenSoftPromptReviewer(
            base_dir=settings.model_base_dir,
            adapter_dir=settings.model_adapter_dir,
            max_length=settings.model_max_length,
        )
    raise ValueError(f"Unknown reviewer backend: {settings.reviewer}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cyberguardian-connector")
    parser.add_argument("--once", action="store_true", help="run one polling pass")
    parser.add_argument(
        "--serve",
        action="store_true",
        help="run the GitHub App webhook HTTP server instead of polling",
    )
    args = parser.parse_args(argv)

    settings = Settings()
    api = ApiClient(settings.api_url, settings.service_token, settings.api_timeout)
    poller = Poller(api, settings, build_reviewer(settings))

    if args.serve:
        from .server import serve

        serve(settings, poller)
        return 0

    while True:
        failed = False
        try:
            errors = poller.run_once()
        except Exception as exc:  # noqa: BLE001 - keep the worker alive
            print(f"connector: {exc}", file=sys.stderr)
            errors = []
            failed = True
        for error in errors:
            print(f"connector: {error}", file=sys.stderr)
        if args.once:
            return 1 if failed else 0
        time.sleep(settings.tick_seconds)


if __name__ == "__main__":
    raise SystemExit(main())
