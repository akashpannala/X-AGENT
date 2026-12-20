from __future__ import annotations

import argparse
import logging
import sys
import time

from app.reviewer import QwenSoftPromptReviewer, Reviewer

from .api import ApiClient
from .poller import Poller
from .settings import Settings

logger = logging.getLogger("cyberguardian.connector")


def build_reviewer(settings: Settings) -> Reviewer:
    if settings.reviewer != "qwen":
        logger.warning(
            "Unsupported reviewer backend '%s'; only 'qwen' is supported", settings.reviewer
        )
        raise ValueError(f"Unknown reviewer backend: {settings.reviewer}")
    return QwenSoftPromptReviewer(
        base_dir=settings.model_base_dir,
        adapter_dir=settings.model_adapter_dir,
        max_length=settings.model_max_length,
    )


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

    try:
        reviewer = build_reviewer(settings)
    except Exception as exc:
        logger.warning("Failed to build reviewer: %s", exc)
        reviewer = None

    poller = Poller(api, settings, reviewer)

    if args.serve:
        from .server import serve

        serve(settings, poller)
        return 0

    while True:
        failed = False
        try:
            errors = poller.run_once()
        except Exception as exc:
            logger.warning("connector poll error: %s", exc)
            errors = []
            failed = True
        for error in errors:
            logger.warning("connector: %s", error)
        if args.once:
            return 1 if failed else 0
        time.sleep(settings.tick_seconds)


if __name__ == "__main__":
    raise SystemExit(main())
