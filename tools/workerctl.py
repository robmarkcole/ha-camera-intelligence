"""Build and manage one synthetic development worker with local Docker."""

import argparse
import hashlib
import ipaddress
import time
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


VOLUME = NAME + "-state"
LABEL = "camera-intelligence.managed"
EXEC = ["exec", NAME, "python", "-Bs", "-m", "dev.https_worker"]


def network(bind, client):
    if bind is None and client is None:
        return ["--network", "none"]
    for address in (bind, client):
        ip = ipaddress.IPv4Address(address)
        if not any(
            ip in ipaddress.ip_network(net)
            for net in (
                (10 << 24, 8),
                (172 << 24 | 16 << 16, 12),
                (192 << 24 | 168 << 16, 16),
            )
        ):
            raise ValueError("Use two private IPv4 addresses")
    if bind == client:
        raise ValueError("Use a separate client")
    return [
        "--network",
        "host",
        "-e",
        "WORKER_BIND=" + bind,
        "-e",
        "WORKER_CLIENT=" + client,
    ]


def owned(kind, name):
    labels = ".Config.Labels" if kind == "container" else ".Labels"
    marker = docker(
        kind, "inspect", "--format", "{{index " + labels + ' "' + LABEL + '"}}', name
    )
    if marker != "1":
        raise ValueError("Refusing to manage an unrelated resource")


def status():
    owned("container", NAME)
    state = docker(
        "inspect",
        "--format",
        "{{.State.Status}} {{.State.Health.Status}} {{.HostConfig.RestartPolicy.Name}}",
        NAME,
    )
    if state.startswith("exited "):
        state = (
            "stopped (manual start required)"
            if docker("inspect", "--format", "{{.State.ExitCode}}", NAME)
            in ("0", "137", "143")
            else "exited"
        )
    print(state)
    return state


def wait_ready():
    for _ in range(30):
        if docker("inspect", "--format", "{{.State.Health.Status}}", NAME) == "healthy":
            status()
            return
        time.sleep(1)
    raise ValueError(
        "Worker unavailable. Check model access, the bind address and port. Use stop to disable retries."
    )


def install(models, bind, client, evaluation=False):
    args = network(bind, client)
    if evaluation:
        args.extend(["-e", "WORKER_EVALUATION=1"])
    mounts = []
    for filename in ("model_int8.onnx", "small_448_int8.onnx"):
        path = models.resolve(strict=True) / filename
        if path.is_symlink() or "," in str(path) or '"' in str(path):
            raise ValueError("Invalid model mount")
        if path.is_file():
            mounts.extend(
                ["--mount", f"type=bind,src={path},dst=/models/{filename},readonly"]
            )
    if not mounts:
        raise ValueError("Missing approved graphs")
    image = docker(
        "image",
        "inspect",
        "--format",
        '{{index .Config.Labels "camera-intelligence.worker"}} {{.Id}}',
        IMAGE,
    )
    if not re.fullmatch(r"2 sha256:[a-f0-9]{64}", image):
        raise ValueError("Build or load the current worker image first")
    if NAME in docker("ps", "-a", "--format", "{{.Names}}").splitlines():
        raise ValueError("Container already exists. Use status or start.")
    if VOLUME not in docker("volume", "ls", "--format", "{{.Name}}").splitlines():
        docker("volume", "create", "--label", LABEL + "=1", VOLUME)
    owned("volume", VOLUME)
    docker(
        "run",
        "-d",
        "--name",
        NAME,
        "--label",
        LABEL + "=1",
        "--pull=never",
        "--restart",
        "unless-stopped",
        "--read-only",
        "--security-opt",
        "no-new-privileges",
        "--cap-drop",
        "ALL",
        "--log-driver",
        "none",
        "--pids-limit",
        "96",
        "--memory",
        "1200m",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,nodev,size=1m,mode=1777",
        "-e",
        "WORKER_PROBE=1",
        "--health-cmd",
        "python -Bs -m dev.https_worker health",
        "--health-interval",
        "5s",
        "--health-timeout",
        "3s",
        "--health-retries",
        "3",
        "-v",
        VOLUME + ":/state",
        *args,
        *mounts,
        image.split()[1],
    )
    wait_ready()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    commands.add_parser("build").add_argument("wheels", type=Path)
    setup = commands.add_parser("install")
    setup.add_argument("models", type=Path)
    setup.add_argument("--bind")
    setup.add_argument("--client")
    setup.add_argument(
        "--evaluation",
        action="store_true",
        help="Accept exact-size RGB snapshots from the paired client",
    )
    for action in ("status", "start", "stop", "restart", "pair", "revoke", "remove"):
        commands.add_parser(action)
    args = cli.parse_args()
    if args.action == "build":
        build(args.wheels)
    elif args.action == "install":
        install(args.models, args.bind, args.client, args.evaluation)
    elif args.action == "status":
        status()
    else:
        owned("container", NAME)
        if args.action in ("pair", "revoke"):
            print(docker(*EXEC, args.action) or "Revoked")
        elif args.action == "remove":
            docker("rm", NAME)
            print("Removed container. Pairing volume retained.")
        elif args.action == "stop":
            docker("stop", "-t", "3", NAME)
            status()
        else:
            docker(args.action, NAME)
            wait_ready()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(
            str(error)
            if isinstance(error, ValueError)
            else "Check local Docker and files"
        )
