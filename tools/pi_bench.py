"""Run Python as a module. Read the verified lab SSH destination from stdin."""

import getpass
import json
import os
import struct
import re
import select
import shlex
import subprocess
import sys
import time
from pathlib import Path

from dev import nano
from tools import dev_ha

DEV = Path(__file__).resolve().parents[1] / "dev"


def worker_command(target, mode=None):
    if not re.fullmatch(
        r"(?:[a-zA-Z0-9_][\w.-]*@)?[a-zA-Z0-9][\w.-]*", target, re.ASCII
    ):
        raise ValueError("Invalid SSH destination")
    source = (DEV / "worker.py").read_text()
    if mode:
        if mode not in nano.MODELS:
            raise ValueError("Unsupported model")
        source = (
            "import sys,struct,pathlib\nsys.path.insert(0, '/tmp')\n"
            f"pathlib.Path('/tmp/worker.py').write_text({source!r})\n"
            f"pathlib.Path('/tmp/nano.py').write_text({(DEV / 'nano.py').read_text()!r})\n"
            "import worker, nano\n"
            f"detect, elapsed = nano.load({mode!r})\n"
            "sys.stdout.buffer.write(struct.pack('!Q', elapsed))\n"
            "worker.serve(sys.stdin.buffer, sys.stdout.buffer, detect)"
        )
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
        "--setenv",
        "ORT_DISABLE_TELEMETRY",
        "1",
        "--setenv",
        "LD_LIBRARY_PATH",
        "/usr/lib/aarch64-linux-gnu/blas:/usr/lib/aarch64-linux-gnu/lapack",
        *(
            ["--ro-bind", "/sys/devices/system/cpu", "/sys/devices/system/cpu"]
            if mode
            else []
        ),
        "/usr/bin/python3",
        "-I",
        "-B",
        "-c",
        source,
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


def ha_command(socket, mode=None):
    # Keep stdin available for replies. Only trusted source goes into tmpfs.
    source = "import sys, pathlib\nsys.path.insert(0, '/tmp')\n"
    for name in ("smoke.py", "worker.py"):
        source += (
            f"pathlib.Path('/tmp/{name}').write_text({(DEV / name).read_text()!r})\n"
        )
    return [
        *dev_ha.command(socket)[:-1],
        "-c",
        source + f"NANO_MODE = {mode!r}\n" + (DEV / "benchmark.py").read_text(),
    ]


def upload(pipe, payload):
    # Raw pipes allow partial writes. Bound startup even if the remote stops reading.
    remaining = memoryview(payload)
    limit = time.monotonic() + 90
    os.set_blocking(pipe.fileno(), False)
    try:
        while remaining:
            wait = limit - time.monotonic()
            if wait <= 0 or not select.select([], [pipe], [], wait)[1]:
                raise TimeoutError("Upload deadline exceeded")
            count = pipe.write(remaining[:65536])
            if count:
                remaining = remaining[count:]
    finally:
        os.set_blocking(pipe.fileno(), True)


def benchmark(target, mode=None):
    socket = subprocess.check_output(
        ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
        text=True,
        stderr=subprocess.DEVNULL,
    ).strip()
    core = ha_command(socket, mode)
    remote = worker_command(target, mode)
    if mode:
        folder = Path(os.environ.get("NANO_ARTIFACTS", "")).resolve()
        if folder.is_relative_to(DEV.parent):
            raise ValueError("Use an external artifact directory")
        payload = nano.bundle(folder, mode)
    start = time.monotonic()
    with subprocess.Popen(
        remote,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        bufsize=0,
    ) as peer:
        try:
            if mode:
                upload(peer.stdin, payload)
                del payload
                if not select.select([peer.stdout], [], [], 30)[0]:
                    raise SystemExit("Pi model setup timed out")
                load_ms = struct.unpack("!Q", peer.stdout.read(8))[0] / 1_000_000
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
    if mode:
        print("Session load (ms)", round(load_ms, 3))
    for row in json.loads(reports[0]):
        print(json.dumps(row))


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--nano", "int8"], ["--nano", "fp32"]):
        sys.exit("Optional arguments are --nano int8 or --nano fp32")
    try:
        destination = (
            getpass.getpass("Verified Pi SSH destination (hidden) ")
            if sys.stdin.isatty()
            else sys.stdin.readline(256)
        )
        benchmark(destination.strip(), sys.argv[2] if len(sys.argv) == 3 else None)
    except (OSError, ValueError, struct.error, subprocess.SubprocessError):
        sys.exit(
            "Lab run aborted. Check the pinned image, worker and transport privately."
        )
