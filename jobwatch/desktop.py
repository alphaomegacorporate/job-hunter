"""Entry point for the packaged dashboard and its collection subprocess."""
from __future__ import annotations

import os
import sys

import config
from jobwatch import app, web


def _initialize_profile() -> None:
    config.APP_HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    config.STATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    config.LINKEDIN_ALERTS_DIR.mkdir(parents=True, exist_ok=True)
    template = config.BASE_DIR / ".env.example"
    settings = config.APP_HOME / ".env"
    if not template.is_file():
        return
    try:
        fd = os.open(settings, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return
    with os.fdopen(fd, "wb") as stream:
        stream.write(template.read_bytes())


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = sys.argv[1:]
    if args == ["--data-dir"]:
        print(config.APP_HOME)
        return 0
    if args[:1] == ["--cli"]:
        return app.main(args[1:])
    if not any(arg in {"-h", "--help"} for arg in args):
        _initialize_profile()
    web.main(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
