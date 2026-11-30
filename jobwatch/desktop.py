"""Entry point for the packaged dashboard and its collection subprocess."""
from __future__ import annotations

import os
import sys
from tempfile import TemporaryDirectory

def _initialize_profile() -> None:
    import config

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


def _launch(args: list[str], *, demo: bool = False) -> int:
    import config
    from jobwatch import app, application_store, web

    if args == ["--data-dir"]:
        print(config.APP_HOME)
        return 0
    if args[:1] == ["--cli"]:
        return app.main(args[1:])
    if not any(arg in {"-h", "--help"} for arg in args):
        _initialize_profile()
        if demo:
            jobs = app.synthetic_jobs()
            app.append_master(jobs)
            if jobs:
                job = jobs[0]
                application_store.write(app.APPLICATIONS, {
                    job["id"]: {"title": job["title"], "link": job["link"], "status": "Candidature préparée"},
                })
    web.main(args)
    return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = sys.argv[1:]
    if args[:1] == ["--demo"]:
        if any(arg in {"--cli", "--data-dir"} for arg in args[1:]):
            print("Utilisez --demo avec les options du tableau de bord.", file=sys.stderr)
            return 2
        with TemporaryDirectory(prefix="jobhunter-demo-") as folder:
            os.environ.update({
                "JOBHUNTER_HOME": folder, "JOBHUNTER_STATE_DIR": ".", "JOBHUNTER_DEMO": "1",
                "MIN_PROFILE_MATCH": "70", "TELEGRAM_BOT_TOKEN": "", "TELEGRAM_CHAT_ID": "",
                **dict.fromkeys(("CANDIDATE_NAME", "CANDIDATE_EMAIL", "CANDIDATE_PHONE", "CANDIDATE_LINKEDIN",
                                 "CANDIDATE_GITHUB", "CANDIDATE_WEBSITE", "CANDIDATE_CV_PATH"), ""),
            })
            return _launch(["--port", "0", *args[1:]], demo=True)
    return _launch(args)


if __name__ == "__main__":
    raise SystemExit(main())
