from __future__ import annotations

import argparse
import sys
import time

from .api import ApiClient
from .settings import Settings
from .worker import Collector


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cyberguardian-collector")
    parser.add_argument("--once", action="store_true", help="run one collection pass")
    args = parser.parse_args(argv)

    settings = Settings()
    api = ApiClient(
        settings.api_url, settings.service_token, settings.api_timeout
    )
    collector = Collector(settings, api)

    while True:
        failed = False
        try:
            errors = collector.run_once()
        except Exception as exc:  # noqa: BLE001 - keep the worker alive
            print(f"collector: {exc}", file=sys.stderr)
            errors = []
            failed = True
        for error in errors:
            print(f"collector: {error}", file=sys.stderr)
        if args.once:
            return 1 if failed or errors else 0
        time.sleep(settings.tick_seconds)


if __name__ == "__main__":
    raise SystemExit(main())
