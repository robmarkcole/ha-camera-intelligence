"""Run Python as a module. Read the verified lab SSH destination from stdin."""

import getpass
import json
import re
import select
import shlex
import subprocess
import sys
import time
from pathlib import Path

from tools import dev_ha

DEV = Path(__file__).resolve().parents[1] / "dev"


def worker_command(target):
    if not re.fullmatch(
        r"(?:[a-zA-Z0-9_][\w.-]*@)?[a-zA-Z0-9][\w.-]*", target, re.ASCII
    ):
        raise ValueError("Invalid SSH destination")
    remote = [
        "bwrap",
        "--unshare-all",
        "--die-with-parent",
        "--new-session",
        "--ro-bind",
        "/usr",
        "/usr",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/bin",
        "/bin",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--tmpfs",
        "/tmp",
        "--clearenv",
        "/usr/bin/python3",
        "-I",
        "-B",
        "-c",
        (DEV / "worker.py").read_text(),
    ]
    return [
        "ssh",
        "-T",
        "-F",
        "/dev/null",
        "-S",
        "none",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "ClearAllForwardings=yes",
        "-o",
        "ForwardAgent=no",
        "-o",
        "ForwardX11=no",
        "-o",
        "ConnectTimeout=8",
        target,
        "grep -aq 'Raspberry Pi 5' /proc/device-tree/model && exec "
        + shlex.join(remote),
    ]


def ha_command(socket):
    # Keep stdin available for replies. Only trusted source goes into tmpfs.
    source = "import sys, pathlib\nsys.path.insert(0, '/tmp')\n"
    for name in ("smoke.py", "worker.py"):
        source += (
            f"pathlib.Path('/tmp/{name}').write_text({(DEV / name).read_text()!r})\n"
        )
    return [
        *dev_ha.command(socket)[:-1],
        "-c",
        source + (DEV / "benchmark.py").read_text(),
    ]


def benchmark(target):
    socket = subprocess.check_output(
        ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
        text=True,
        stderr=subprocess.DEVNULL,
    ).strip()
    core = ha_command(socket)
    remote = worker_command(target)
    start = time.monotonic()
    with subprocess.Popen(
        remote,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        bufsize=0,
    ) as peer:
        try:
            if (
                not select.select([peer.stdout], [], [], 15)[0]
                or peer.stdout.read(4) != b"LAB1"
            ):
                raise SystemExit(
                    "Worker startup failed. Check verified SSH and sandbox availability."
                )
            ready = round((time.monotonic() - start) * 1000, 2)
            result = subprocess.run(
                core,
                stdin=peer.stdout,
                stdout=peer.stdin,
                stderr=subprocess.PIPE,
                timeout=180,
                check=True,
            )
            peer.stdin.close()
            if peer.wait(timeout=5):
                raise SystemExit("Worker exited abnormally")
        finally:
            if peer.poll() is None:
                peer.kill()
    reports = [
        line[4:] for line in result.stderr.splitlines() if line.startswith(b"LAB ")
    ]
    if len(reports) != 1:
        raise ValueError("Missing aggregate report")
    print("SSH and worker ready (ms)", ready)
    for row in json.loads(reports[0]):
        print(json.dumps(row))


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("Supply the lab SSH destination on stdin only")
    try:
        destination = (
            getpass.getpass("Verified Pi SSH destination (hidden) ")
            if sys.stdin.isatty()
            else sys.stdin.readline(256)
        )
        benchmark(destination.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        sys.exit(
            "Lab run aborted. Check the pinned image, worker and transport privately."
        )
