"""Launch a disposable dev Core. Never accept an HA address or config directory."""

import subprocess
import sys
from pathlib import Path

IMAGE = "ghcr.io/home-assistant/home-assistant@sha256:03c0f60f78b6957be16883a996aca11ba3b8bb9cdde4110e6f926a85cdcb2c6d"
SMOKE = Path(__file__).resolve().parents[1] / "dev" / "smoke.py"


def command(socket):
    if not socket.startswith("unix:///"):
        raise SystemExit("Local Docker socket required")
    return [
        "docker",
        "--host",
        socket,
        "run",
        "--rm",
        "-i",
        "--pull=never",
        "--network=none",
        "--log-driver=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--tmpfs",
        "/config:rw,nosuid,nodev,size=64m",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,size=64m",
        "--entrypoint",
        "python",
        IMAGE,
        "-I",
        "-B",
        "-",
    ]


def main(args):
    if args == ["--image"]:
        print(IMAGE)
        return
    if args:
        raise SystemExit("Usage: python3 tools/dev_ha.py [--image]")
    socket = subprocess.check_output(
        ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
        text=True,
    ).strip()
    result = subprocess.run(command(socket), input=SMOKE.read_bytes())
    if result.returncode:
        raise SystemExit("Isolated dev HA test failed")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, subprocess.CalledProcessError):
        sys.exit("Check local Docker availability")
