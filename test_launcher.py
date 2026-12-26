"""Launch checks use temporary files, ephemeral ports and no desktop browser."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
from threading import Thread
import unittest
from unittest.mock import Mock, patch

import launcher


class Health(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200 if self.path == "/health" else 404)
        self.end_headers()
        self.wfile.write(json.dumps(self.server.info).encode())


class LauncherTests(unittest.TestCase):
    def test_foreign_port_and_existing_workspace(self):
        with ThreadingHTTPServer((launcher.LOOPBACK, 0), Health) as server:
            server.info = dict(service="LabelLens", api="review/v1", workspace="different")
            occupied = server.server_port
            thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.04})
            thread.start()
            try:
                with socket.socket() as probe:
                    probe.bind((launcher.LOOPBACK, 0))
                    free = probe.getsockname()[1]
                self.assertEqual(launcher.choose_port([occupied, free]), (free, False))
                with self.assertRaises(RuntimeError):
                    launcher.choose_port([occupied])
                server.info["workspace"] = launcher.WORKSPACE
                server.info["api"] = "unknown"
                self.assertFalse(launcher.is_ready(occupied))
                del server.info["api"]
                server.info["version"] = "2.0"
                self.assertTrue(launcher.is_ready(occupied))
                server.info["api"] = "review/v1"
                del server.info["version"]
                self.assertEqual(launcher.choose_port([free, occupied]), (occupied, True))
                with patch.object(launcher, "PORTS", [occupied]), patch("launcher.subprocess.Popen") as spawn:
                    self.assertEqual(launcher.run(show_browser=False), 0)
                    spawn.assert_not_called()
            finally:
                server.shutdown()
                thread.join()

    def test_start_failure(self):
        with patch("launcher.is_ready", return_value=False):
            with self.assertRaisesRegex(RuntimeError, "提前退出"):
                launcher.wait_ready(Mock(poll=lambda: 1), 0)
            with self.assertRaisesRegex(RuntimeError, "超时"):
                launcher.wait_ready(Mock(), 0, timeout=0)

    @unittest.skipUnless(os.name == "nt", "cmd.exe only")
    def test_start_cmd(self):
        with tempfile.TemporaryDirectory(prefix="复核 工作台 ") as tmp:
            folder = Path(tmp)
            shutil.copy(launcher.ROOT / "start.cmd", folder)
            (folder / "app.py").write_text("raise AssertionError")
            (folder / "launcher.py").write_text(
                "import sys; assert sys.argv[1:] == ['--no-browser']; print('READY')"
            )
            result = subprocess.run(
                ["cmd.exe", "/d", "/c", "start.cmd", "--no-browser"], cwd=folder,
                capture_output=True, timeout=20
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(b"READY", result.stdout)
