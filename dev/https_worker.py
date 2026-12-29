"""Single-client HTTPS worker with explicit pixel evaluation opt-in."""

import hashlib
import ipaddress
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import secrets
import ssl
import subprocess
import sys
import time

from dev import nano, worker

STATE = Path("/state")
MODES = {"nano": "int8", "small": "small"}


SIDES = {"nano": 384, "small": 448}


def allowed_pixels(name, size, enabled):
    return enabled is True and name in SIDES and size == 3 * SIDES[name] ** 2


def evaluation_enabled():
    return os.environ.get("WORKER_EVALUATION") == "1"


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def write(path, data):
    temp = path.with_suffix(".new")
    temp.write_text(data)
    temp.replace(path)


def issue(root):
    if (root / "grant").exists():
        raise ValueError("Revoke the current pairing first")
    code = secrets.token_hex(24)
    cert = ssl.PEM_cert_to_DER_cert((root / "cert.pem").read_text())
    write(root / "pending", json.dumps([time.time() + 300, digest(code)]))
    return hashlib.sha256(cert).hexdigest() + "." + code


def exchange(root, code):
    pending = root / "pending"
    if (root / "grant").exists() or not pending.exists():
        return None
    deadline, expected = json.loads(pending.read_text())
    if time.time() >= deadline or not secrets.compare_digest(expected, digest(code)):
        return None
    pending.unlink()
    key = secrets.token_hex(32)
    write(root / "grant", digest(key))
    return key


def authorized(root, header):
    grant = root / "grant"
    return (
        header.startswith("Bearer ")
        and grant.is_file()
        and secrets.compare_digest(grant.read_text(), digest(header[7:]))
    )


class Engine:
    def __init__(self, folder):
        self.folder = folder
        self.active = None
        self.detect = None
        self.models = []
        for name, mode in MODES.items():
            if self.path(mode).is_file():
                self.read(mode)
                self.models.append(name)
        if not self.models:
            raise ValueError("No verified models")

    def path(self, mode):
        return self.folder / nano.MODELS[mode][0]

    def read(self, mode):
        path = self.path(mode)
        if path.is_symlink() or path.stat().st_size > nano.LIMIT:
            raise ValueError("Invalid artifact")
        return nano.verify(path.read_bytes(), nano.MODELS[mode][1])

    def run(self, name, image, pixels=False):
        valid = (
            allowed_pixels(name, len(image), evaluation_enabled())
            if pixels
            else worker.identify(image) in (2, 3)
        )
        if name not in self.models or not valid:
            raise ValueError("Unsupported input")
        if self.active != name:
            import numpy as np
            import onnxruntime as ort
            from PIL import Image

            ort.disable_telemetry_events()
            mode = MODES[name]
            model = self.read(mode)
            self.active = self.detect = None
            self.detect, _ = nano.build_detector(
                mode, model, ort, np, Image, True, None
            )
            self.active = name
        kind, score, stages, boxes = self.detect(image, localized=True, pixels=pixels)
        return {
            "model": name,
            "label": (*worker.LABELS, "none")[kind],
            "score": score,
            "inference_ms": stages[2] / 1_000_000,
            "objects": [(worker.LABELS[k], s, b) for k, s, b in boxes],
        }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, data=None):
        raw = json.dumps(data, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/health":
            return self.reply(200, {"version": 1})
        if not authorized(STATE, self.headers.get("Authorization", "")):
            return self.reply(401)
        if self.path == "/models":
            return self.reply(200, {"models": self.server.engine.models})
        self.reply(404)

    def do_POST(self):
        pixels = self.path == "/evaluate"
        if self.path not in ("/pair", "/detect", "/evaluate") or (
            pixels and not evaluation_enabled()
        ):
            return self.reply(404)
        pairing = self.path == "/pair"
        if not pairing and not authorized(STATE, self.headers.get("Authorization", "")):
            return self.reply(401)
        lengths = self.headers.get_all("Content-Length", [])
        if (
            "Transfer-Encoding" in self.headers
            or len(lengths) != 1
            or not lengths[0].isdecimal()
            or len(lengths[0]) > 6
        ):
            return self.reply(400)
        size = int(lengths[0])
        model = self.headers.get("X-Model")
        if pixels:
            if model not in self.server.engine.models or not allowed_pixels(
                model, size, evaluation_enabled()
            ):
                return self.reply(413)
        elif not 0 < size <= (128 if pairing else worker.MAX_BYTES):
            return self.reply(413)
        data = self.rfile.read(size)
        if len(data) != size:
            return self.reply(400)
        if pairing:
            key = exchange(STATE, data.decode("ascii", errors="replace"))
            if key is None:
                return self.reply(403)
            return self.reply(
                200,
                {
                    "key": key,
                    "models": self.server.engine.models,
                    "evaluation": evaluation_enabled(),
                },
            )
        if self.headers.get_content_type() != (
            "application/octet-stream" if pixels else "image/jpeg"
        ):
            return self.reply(415)
        try:
            result = self.server.engine.run(model, data, pixels=pixels)
        except ValueError:
            return self.reply(422)
        except Exception:
            return self.reply(503)
        self.reply(200, result)


class Server(HTTPServer):
    request_queue_size = 4

    def service_actions(self):
        if os.environ.get("WORKER_PROBE") == "1":
            Path("/tmp/ready").touch()

    def get_request(self):
        conn, addr = super().get_request()
        if self.client and addr[0] != self.client:
            conn.close()
            raise ConnectionRefusedError()
        conn.settimeout(4)
        return self.context.wrap_socket(conn, server_side=True), addr

    def handle_error(self, *args):
        pass


def serve():
    cert = STATE / "cert.pem"
    private = STATE / "key.pem"
    if not cert.exists() and not private.exists() and not (STATE / "grant").exists():
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "ec",
                "-pkeyopt",
                "ec_paramgen_curve:prime256v1",
                "-nodes",
                "-days",
                "365",
                "-subj",
                "/CN=worker",
                "-keyout",
                str(private),
                "-out",
                str(cert),
            ],
            stderr=subprocess.DEVNULL,
            check=True,
        )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert, private)
    bind = os.environ.get("WORKER_BIND", "localhost")
    client = os.environ.get("WORKER_CLIENT")
    if bind != "localhost" or client is not None:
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
                raise ValueError("Private IPv4 required")
        if bind == client:
            raise ValueError("Expected a separate client")
    with Server((bind, 8443), Handler) as server:
        server.client = client
        server.context = context
        server.engine = Engine(Path("/models"))
        server.serve_forever()


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["pair"]:
        print(issue(STATE))
    elif sys.argv[1:] == ["revoke"]:
        for item in ("pending", "grant"):
            (STATE / item).unlink(missing_ok=True)
    elif sys.argv[1:] == ["health"]:
        ready = Path("/tmp/ready")
        sys.exit(
            0 if ready.exists() and 0 <= time.time() - ready.stat().st_mtime < 15 else 1
        )
    elif len(sys.argv) == 1:
        serve()
    else:
        raise SystemExit("Expected pair or revoke")
