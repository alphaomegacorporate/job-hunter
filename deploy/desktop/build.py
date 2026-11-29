"""Build the installer for the current operating system and architecture."""
from __future__ import annotations

import argparse
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
SOURCES = Path(__file__).resolve().parent


def bundle(work: Path, system: str) -> Path:
    dist = work / "bundle"
    extra = ["--windowed", "--osx-bundle-identifier", "io.github.alphaomegacorporate.jobhunter"] if system == "Darwin" else []
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--onedir", "--name", "JobHunter",
        "--distpath", str(dist), "--workpath", str(work / "build"), "--specpath", str(work),
        "--paths", str(ROOT), "--log-level", "WARN",
        "--add-data", f"{ROOT / 'jobwatch' / 'static'}:jobwatch/static",
        "--add-data", f"{ROOT / '.env.example'}:.",
        *extra, str(ROOT / "jobwatch" / "desktop.py"),
    ], cwd=ROOT, check=True)
    return dist / ("JobHunter.app" if system == "Darwin" else "JobHunter")


def windows_installer(app: Path, out: Path, version: str) -> Path:
    program_files = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
    compiler = shutil.which("ISCC.exe") or program_files / "Inno Setup 6" / "ISCC.exe"
    subprocess.run([
        str(compiler), f"/DAppVersion={version}", f"/DBundleDir={app}",
        f"/O{out}", str(SOURCES / "windows.iss"),
    ], check=True)
    return out / f"job-hunter-{version}-windows-x64-setup.exe"


def macos_installer(app: Path, work: Path, out: Path, version: str, arch: str) -> Path:
    staging = work / "dmg"
    staging.mkdir()
    subprocess.run(["ditto", str(app), str(staging / app.name)], check=True)
    (staging / "Applications").symlink_to("/Applications", target_is_directory=True)
    artifact = out / f"job-hunter-{version}-macos-{arch}.dmg"
    subprocess.run([
        "hdiutil", "create", "-ov", "-format", "UDZO", "-volname", "Job Hunter",
        "-srcfolder", str(staging), str(artifact),
    ], check=True)
    return artifact


def linux_installer(app: Path, work: Path, out: Path, version: str, arch: str) -> Path:
    deb_arch = {"x64": "amd64", "arm64": "arm64"}[arch]
    staging = work / "deb"
    library = staging / "usr/lib/job-hunter"
    library.parent.mkdir(parents=True)
    shutil.copytree(app, library, symlinks=True)
    launcher = staging / "usr/bin/job-hunter"
    launcher.parent.mkdir()
    launcher.symlink_to("../lib/job-hunter/JobHunter")
    desktop = staging / "usr/share/applications"
    desktop.mkdir(parents=True)
    shutil.copy2(SOURCES / "job-hunter.desktop", desktop)
    docs = staging / "usr/share/doc/job-hunter"
    docs.mkdir(parents=True)
    shutil.copy2(ROOT / "LICENSE", docs / "copyright")
    metadata = staging / "DEBIAN"
    metadata.mkdir()
    libc, libc_version = platform.libc_ver()
    if libc != "glibc" or not libc_version:
        raise RuntimeError("Le paquet .deb doit être construit sur une distribution glibc.")
    (metadata / "control").write_text(
        f"Package: job-hunter\nVersion: {version}\nArchitecture: {deb_arch}\n"
        f"Depends: libc6 (>= {libc_version}), zlib1g\n"
        "Section: utils\nPriority: optional\n"
        "Maintainer: Job Hunter <berlinkoueni25@gmail.com>\n"
        "Homepage: https://github.com/alphaomegacorporate/job-hunter\n"
        "Description: Local job and freelance opportunity monitor\n"
        " Collect opportunities and track applications in a local dashboard.\n",
        encoding="utf-8",
    )
    artifact = out / f"job-hunter-{version}-linux-{arch}.deb"
    subprocess.run(["dpkg-deb", "--root-owner-group", "--build", str(staging), str(artifact)], check=True)
    return artifact


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=ROOT / "dist" / "desktop", type=Path)
    parser.add_argument("--version", default="0.1.1")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", args.version):
        parser.error("--version doit utiliser le format majeur.mineur.correctif")
    system = platform.system()
    machine = platform.machine().lower()
    arch = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}.get(machine)
    if not arch or system not in {"Windows", "Darwin", "Linux"} or (system == "Windows" and arch != "x64"):
        parser.error(f"Plateforme non prise en charge : {system} {machine}")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="jobhunter-build-") as temp:
        work = Path(temp)
        app = bundle(work, system)
        if system == "Windows":
            artifact = windows_installer(app, out, args.version)
        elif system == "Darwin":
            artifact = macos_installer(app, work, out, args.version, arch)
        else:
            artifact = linux_installer(app, work, out, args.version, arch)
    with artifact.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    artifact.with_suffix(artifact.suffix + ".sha256").write_text(f"{digest}  {artifact.name}\n", encoding="ascii")
    print(artifact)


if __name__ == "__main__":
    main()
