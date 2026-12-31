"""Run Python as a module. Read the verified lab SSH destination from stdin."""

from contextlib import ExitStack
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


def worker_command(
    target,
    mode=None,
    *,
    scenes=False,
    multi=False,
    visits=False,
    held_out=False,
    regions=False,
):
    if not re.fullmatch(
        r"(?:[a-zA-Z0-9_][\w.-]*@)?[a-zA-Z0-9][\w.-]*", target, re.ASCII
    ):
        raise ValueError("Invalid SSH destination")
    source = (DEV / "worker.py").read_text()
    if held_out and not visits:
        raise ValueError("Held-out data requires visit mode")
    if visits and not scenes:
        raise ValueError("Visit replay requires scene mode")
    if (scenes or multi) and mode not in ("int8", "small"):
        raise ValueError("Multi-object inference requires INT8")
    if held_out not in (False, True, "v1", "v2", "v3"):
        raise ValueError("Unknown visit suite")
    temporal = (multi and not scenes) or held_out == "v3"
    if regions and (not temporal or mode != "int8"):
        raise ValueError("Regions require confidence-aware Nano INT8 inference")
    if mode:
        if mode not in nano.MODELS:
            raise ValueError("Unsupported model")
        source = (
            "import sys,struct,pathlib\nsys.path.insert(0, '/tmp')\n"
            f"pathlib.Path('/tmp/worker.py').write_text({source!r})\n"
            f"pathlib.Path('/tmp/nano.py').write_text({(DEV / 'nano.py').read_text()!r})\n"
            "import worker, nano\n"
            f"regions = nano.Regions() if {regions!r} else None\n"
            f"detect, elapsed = nano.load({mode!r}, temporal={temporal!r}, regions=regions)\n"
            "sys.stdout.buffer.write(struct.pack('!Q', elapsed))\n"
        )
        if scenes or multi:
            source += (
                f"pathlib.Path('/tmp/scene_wire.py').write_text({(DEV / 'scene_wire.py').read_text()!r})\n"
                "import scene_wire\n"
            )
        extension = "scene_wire" if scenes or multi else "None"
        if visits:
            extension = "scene_wire.HELD_OUT" if held_out else "scene_wire.VISITS"
        if held_out == "v2":
            extension = "scene_wire.SPATIAL"
        if held_out == "v3":
            extension = "scene_wire.CONFIDENCE"
        source += f"worker.serve(sys.stdin.buffer, sys.stdout.buffer, detect, {extension}, scenes={scenes!r})"
        if regions and held_out == "v3":
            source += "\nsys.stdout.buffer.write(regions.summary())\n"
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


def upload(pipe, payload, timeout=90):
    # Raw pipes allow partial writes. Bound startup even if the remote stops reading.
    remaining = memoryview(payload)
    limit = time.monotonic() + timeout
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


def read_exact(stream, length, timeout):
    deadline = time.monotonic() + timeout
    data = bytearray()
    while len(data) < length:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([stream], [], [], remaining)[0]:
            raise TimeoutError("Peer deadline exceeded")
        block = stream.read(length - len(data))
        if not block:
            raise EOFError("Peer disconnected")
        data.extend(block)
    return bytes(data)


def worker_payload(mode):
    folder = Path(os.environ.get("NANO_ARTIFACTS", "")).resolve()
    if folder.is_relative_to(DEV.parent):
        raise ValueError("Use an external artifact directory")
    return nano.bundle(folder, mode)


def connect(
    stack,
    target,
    mode,
    payload,
    *,
    scenes=False,
    multi=False,
    visits=False,
    held_out=False,
    regions=False,
):
    start = time.monotonic()
    peer = stack.enter_context(
        subprocess.Popen(
            worker_command(
                target,
                mode,
                scenes=scenes,
                multi=multi,
                visits=visits,
                held_out=held_out,
                regions=regions,
            ),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
        )
    )
    stack.callback(peer.kill)
    load_ms = None
    if mode:
        upload(peer.stdin, payload)
        load_ms = struct.unpack("!Q", read_exact(peer.stdout, 8, 30))[0] / 1_000_000
    if read_exact(peer.stdout, 4, 15) != b"LAB1":
        raise ValueError("Worker startup failed")
    return peer, load_ms, round((time.monotonic() - start) * 1000, 2)


def region_summary(peer, requests):
    """On clean input EOF only, collect three counters outside the timed loop."""
    peer.stdin.close()
    raw = read_exact(peer.stdout, nano.REGION_SUMMARY.size, 10)
    runs, refined, added = nano.REGION_SUMMARY.unpack(raw)
    if (
        peer.wait(timeout=10)
        or not 0 <= added <= refined <= runs <= (requests + 1) // 2
    ):
        raise ValueError("Invalid region summary")
    return {
        "requests": requests,
        "crops": runs,
        "refined": refined,
        "below_floor": added,
    }


def local_socket():
    return subprocess.check_output(
        ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
        text=True,
        stderr=subprocess.DEVNULL,
    ).strip()


def benchmark(target, mode=None):
    core = ha_command(local_socket(), mode)
    payload = worker_payload(mode) if mode else None
    with ExitStack() as stack:
        peer, load_ms, ready = connect(stack, target, mode, payload)
        del payload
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
    except (OSError, EOFError, ValueError, struct.error, subprocess.SubprocessError):
        sys.exit(
            "Lab run aborted. Check the pinned image, worker and transport privately."
        )
