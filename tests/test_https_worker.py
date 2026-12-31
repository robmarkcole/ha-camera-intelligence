"""Offline pairing and generated-input boundaries."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from dev import https_worker as service


class WorkerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "cert.pem").touch()

    def invite(self):
        with patch.object(service.ssl, "PEM_cert_to_DER_cert", return_value=b"test"):
            pin, code = service.issue(self.root).split(".")
        self.assertEqual(pin, service.digest("test"))
        return code

    def test_only_latest_invite_works_once(self):
        old, current = self.invite(), self.invite()
        self.assertIsNone(service.exchange(self.root, old))
        key = service.exchange(self.root, current)
        self.assertIsNotNone(key)
        self.assertIsNone(service.exchange(self.root, current))
        self.assertFalse((self.root / "pending").exists())
        with self.assertRaises(ValueError):
            self.invite()
        grant = self.root / "grant"
        self.assertEqual(grant.read_text(), service.digest(key))
        header = "Bearer " + key
        self.assertTrue(service.authorized(self.root, header))
        self.assertFalse(service.authorized(self.root, key))
        self.assertFalse(service.authorized(self.root, header + "x"))
        grant.unlink()
        self.assertFalse(service.authorized(self.root, header))

    def test_expires_at_deadline(self):
        code = self.invite()
        deadline, hashed = json.loads((self.root / "pending").read_text())
        self.assertEqual(hashed, service.digest(code))
        with patch.object(service.time, "time", return_value=deadline):
            self.assertIsNone(service.exchange(self.root, code))
        self.assertFalse((self.root / "grant").exists())

    def test_missing_or_corrupt_artifact(self):
        with self.assertRaises(ValueError):
            service.Engine(self.root)
        for mode in service.MODES.values():
            path = self.root / service.nano.MODELS[mode][0]
            path.write_bytes(b"invalid")
            with self.assertRaises(ValueError):
                service.Engine(self.root)
            path.unlink()

    def test_reject_before_runtime_import(self):
        engine = object.__new__(service.Engine)
        engine.models = ["small"]
        for model in ("nano", "small"):
            with self.assertRaises(ValueError):
                engine.run(model, b"unknown")

    def test_reject_before_tls(self):
        from unittest.mock import Mock

        server = object.__new__(service.Server)
        server.client = "allowed"
        server.context = Mock()
        connection = Mock()
        with patch(
            "http.server.HTTPServer.get_request",
            return_value=(connection, ("other", 1)),
        ):
            with self.assertRaises(OSError):
                server.get_request()
        connection.close.assert_called_once()
        server.context.wrap_socket.assert_not_called()

    def test_evaluation_rejects_before_reading_body(self):
        from unittest.mock import Mock

        handler = object.__new__(service.Handler)
        handler.path = "/evaluate"
        handler.server = Mock()
        handler.server.engine.models = ["small"]
        handler.headers = Mock()
        handler.headers.get.return_value = "small"
        handler.headers.get_all.return_value = ["1"]
        handler.headers.__contains__ = Mock(return_value=False)
        handler.rfile = Mock()
        handler.reply = Mock()
        for enabled, authorized, status in (
            (False, True, 404),
            (True, False, 401),
            (True, True, 413),
        ):
            with (
                patch.object(service, "evaluation_enabled", return_value=enabled),
                patch.object(service, "authorized", return_value=authorized),
            ):
                handler.do_POST()
            handler.reply.assert_called_with(status)
        handler.rfile.read.assert_not_called()
        handler.server.engine.run.assert_not_called()

    def test_evaluation_requires_opt_in_and_exact_rgb_length(self):
        for name, side in (("small", 448), ("nano", 384)):
            size = side * side * 3
            self.assertFalse(service.allowed_pixels(name, size, False))
            self.assertFalse(service.allowed_pixels(name, size - 1, True))
            self.assertFalse(service.allowed_pixels(name, size + 1, True))
            self.assertTrue(service.allowed_pixels(name, size, True))
        self.assertFalse(service.allowed_pixels("other", 0, True))
