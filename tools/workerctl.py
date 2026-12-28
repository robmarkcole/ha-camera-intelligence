"""Build and manage one synthetic development worker with local Docker."""

import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
NAME = "camera-intelligence-dev"
IMAGE = NAME + ":trial"


def docker(*args):
    return subprocess.check_output(
        ["docker", *args], stderr=subprocess.PIPE, text=True
    ).strip()


def wheels(folder, expected):
    paths = sorted(folder.glob("*.whl"))
    if not paths or len(paths) != len(expected):
        raise ValueError("Supply exactly the approved wheels")
    found = set()
    for path in paths:
        if path.is_symlink() or not path.is_file():
            raise ValueError("Expected regular files")
        with path.open("rb") as stream:
            found.add(hashlib.file_digest(stream, "sha256").hexdigest())
    if found != expected:
        raise ValueError("Runtime digest mismatch")
    return paths


def build(folder):
    manifest = ROOT / "worker/requirements.txt"
    pins = set(re.findall(r"sha256:([a-f0-9]{64})", manifest.read_text()))
    if len(pins) != 6:
        raise ValueError("Unexpected runtime manifest")
    with tempfile.TemporaryDirectory() as staging:
        stage = Path(staging)
        for source in wheels(folder, pins):
            shutil.copyfile(source, stage / source.name)
        for relative in (
            "worker/Dockerfile",
            "worker/requirements.txt",
            "dev/worker.py",
            "dev/nano.py",
            "dev/https_worker.py",
        ):
            target = stage / relative
            target.parent.mkdir(exist_ok=True)
            shutil.copyfile(ROOT / relative, target)
        docker(
            "build",
            "--network",
            "none",
            "--platform",
            "linux/arm64",
            "-f",
            str(stage / "worker/Dockerfile"),
            "-t",
            IMAGE,
            str(stage),
        )
    print(docker("image", "inspect", "--format", "{{.Id}}", IMAGE))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    commands.add_parser("build").add_argument("wheels", type=Path)
    args = cli.parse_args()
    if args.action == "build":
        build(args.wheels)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(
            str(error)
            if isinstance(error, ValueError)
            else "Check local Docker and files"
        )
