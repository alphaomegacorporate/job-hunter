"""Exercise an installer in an isolated, disposable user profile."""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import subprocess
import time
from contextlib import contextmanager
from datetime import datetime
from email.utils import format_datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import ProxyHandler, Request, build_opener


@contextmanager
def installed_app(artifact: Path, work: Path):
    system = platform.system()
    destination = work / "installed"
    if system == "Windows":
        import winreg

        key = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{F9A3EBCB-17F0-4E8B-A51C-226482776930}_is1"
        for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, access=winreg.KEY_READ | view):
                    raise RuntimeError("Job Hunter est déjà installé. Exécutez ce test dans un compte Windows de test.")
            except FileNotFoundError:
                pass
        subprocess.run([
            str(artifact), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/DIR={destination}",
        ], check=True, timeout=120)
        binary = destination / "JobHunter.exe"
        try:
            yield binary
        finally:
            subprocess.run([
                str(destination / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
            ], check=True, timeout=120)
        assert not binary.exists()
    elif system == "Darwin":
        mount = work / "dmg"
        mount.mkdir()
        subprocess.run([
            "hdiutil", "attach", str(artifact), "-nobrowse", "-readonly", "-mountpoint", str(mount),
        ], check=True, timeout=120)
        try:
            app = destination / "JobHunter.app"
            destination.mkdir()
            subprocess.run(["ditto", str(mount / app.name), str(app)], check=True, timeout=120)
        finally:
            subprocess.run(["hdiutil", "detach", str(mount)], check=True, timeout=60)
        subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True, timeout=60)
        yield app / "Contents/MacOS/JobHunter"
    else:
        subprocess.run(["dpkg-deb", "-x", str(artifact), str(destination)], check=True, timeout=120)
        assert (destination / "usr/share/applications/job-hunter.desktop").is_file()
        yield destination / "usr/bin/job-hunter"


def check_dashboard(binary: Path, profile: Path, env: dict[str, str]) -> None:
    cli = subprocess.check_output([binary, "--cli", "--ats-catalog-status"], env=env, encoding="utf-8", timeout=20)
    assert "Catalogue local" in cli, cli
    opener = build_opener(ProxyHandler({}))
    log = profile.parent / "dashboard.log"
    with log.open("wb") as stream:
        dashboard = subprocess.Popen([binary, "--no-browser", "--port", "0"], env=env, stdout=stream, stderr=stream)
        try:
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline and dashboard.poll() is None:
                match = re.search(r"http://127\.0\.0\.1:\d+", log.read_text(encoding="utf-8"))
                if match:
                    base = match.group()
                    break
                time.sleep(0.15)
            else:
                raise AssertionError(log.read_text(encoding="utf-8"))

            def request(path: str, data: dict | None = None):
                headers = {"Origin": base, "Content-Type": "application/json"} if data is not None else {}
                payload = json.dumps(data).encode() if data is not None else None
                req = Request(base + path, data=payload, headers=headers)
                with opener.open(req, timeout=8) as response:
                    body = response.read()
                    return json.loads(body) if response.headers.get_content_type() == "application/json" else body

            assert b"Job Hunter" in request("/")
            assert len(request("/styles.css")) > 200
            assert request("/api/status")["sources"] > 0
            assert "TELEGRAM_BOT_TOKEN=\n" in (profile / ".env").read_text(encoding="utf-8")
            assert request("/api/applications")["applications"]["existing"]["notes"] == "Données de la version précédente"
            assert request("/api/prospects")["prospects"] == []
            empty = request("/api/conferences")
            assert empty["conferences"] == []
            conference = {
                "url": "https://example.org/pitch", "title": "Startup pitch test",
                "kind": "pitch", "deadline": "2027-12-12",
            }
            assert request("/api/conferences/add", conference)["ok"]
            assert request("/api/conferences/action", {
                "kind": "pitch", "url": conference["url"], "status": "saved",
            })["ok"]
            assert request("/api/conferences")["conferences"][0]["status"] == "saved"
            alert = profile / "data/linkedin_alerts" / "demo.eml"
            alert.write_text(
                "From: alerts@example.org\nSubject: Test\nContent-Type: text/html; charset=utf-8\n"
                f"Date: {format_datetime(datetime.now().astimezone())}\n\n"
                '<div><a href="https://www.linkedin.com/jobs/view/123/">Développeur Full-Stack React / Node.js</a>'
                " CDI Luxembourg TypeScript JavaScript React Node.js contact@example.org</div>",
                encoding="utf-8",
            )
            assert request("/api/run?source=LinkedIn", {})["ok"]
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                status = request("/api/status")
                if not status["running"]:
                    assert status["last_status"] == "Terminé", status
                    break
                time.sleep(0.15)
            else:
                raise AssertionError("Le scan local n'a pas terminé.")
            jobs = request("/api/jobs")["jobs"]
            assert len(jobs) == 1 and "Développeur" in jobs[0]["title"], jobs
            assert any((profile / "rapports").glob("*.pdf"))
            pack = request("/api/packs", {"job_id": jobs[0]["id"]})
            assert pack["ok"]
            assert request(pack["downloads"]["pitch_et_lettre.md"])
            assert next((profile / "packs").glob("*/pitch_et_lettre.md")).is_file()
            assert (profile / "applications.json").is_file()
            assert request("/api/applications")["applications"]["existing"]["status"] == "Favori"
            if "Sauvegarde chiffrée".encode("utf-8") in request("/"):
                archive = request("/api/backup/export", {"password": "Secret de test du paquet"})
                assert archive.startswith(b"JobHunter Backup 1\n")
        finally:
            dashboard.terminate()
            try:
                dashboard.wait(timeout=8)
            except subprocess.TimeoutExpired:
                dashboard.kill()
                dashboard.wait(timeout=8)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="jobhunter-smoke-") as temp:
        work = Path(temp)
        profile = work / "Données de test"
        profile.mkdir()
        (profile / "applications.json").write_text(json.dumps({
            "existing": {"status": "Favori", "title": "Candidature existante", "notes": "Données de la version précédente"},
        }, ensure_ascii=False), encoding="utf-8")
        env = {**os.environ, "JOBHUNTER_HOME": str(profile), "JOBHUNTER_STATE_DIR": ".",
               "TELEGRAM_BOT_TOKEN": "", "TELEGRAM_CHAT_ID": "", "LINKEDIN_GUEST_ENABLED": "false",
               "MIN_PROFILE_MATCH": "70"}
        with installed_app(args.artifact.resolve(), work) as binary:
            check_dashboard(binary, profile, env)
        assert (profile / "applications.json").is_file()
    print("Installation, démarrage, collecte locale et données utilisateur vérifiés.")


if __name__ == "__main__":
    main()
