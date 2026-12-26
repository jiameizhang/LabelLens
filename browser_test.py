"""Optional end-to-end check. Requires node, playwright and Microsoft Edge.

The browser and SQLite database are disposable. Only screenshots survive.
"""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import threading
import zipfile

import app


def verify_downloads(folder):
    for mode in ("file", "service"):
        for source, labels in (("paste", {"01": "refund"}),
                               ("csv", {"L-02": "delivery", "L-03": "refund"})):
            path = folder / f"{mode}-{source}.zip"
            with zipfile.ZipFile(path) as z:
                if z.testzip() is not None:
                    raise AssertionError(f"Corrupt archive: {path.name}")
                rows = [json.loads(line) for line in z.read("completed.jsonl").splitlines()]
                if len(rows) != len(labels) or {r["id"]: r["label"] for r in rows} != labels:
                    raise AssertionError(f"Wrong label set in {path.name}")
                if source == "csv" and not any(r["text"] == "请问,什么时候发货？" for r in rows):
                    raise AssertionError(f"Quoted UTF-8 text lost in {path.name}")


def main():
    with tempfile.TemporaryDirectory() as tmp, app.ThreadingHTTPServer(
            ("127.0.0.1", 0), app.Handler) as server:
        folder = Path(tmp)
        app.DB = folder / "test.db"
        app.HOST = f"127.0.0.1:{server.server_port}"
        with closing(sqlite3.connect(app.DB)) as conn:
            server.demo = app.setup(conn)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .05})
        thread.start()
        try:
            env = dict(os.environ, LABELLENS_TEMP_TEST="1", LABELLENS_DOWNLOADS=str(folder),
                       LABELLENS_BASE_URL="http://" + app.HOST)
            subprocess.run([env.get("NODE_BIN", "node"), "smoke.cjs"], check=True,
                           env=env, cwd=app.ROOT, timeout=180)
            verify_downloads(folder)
            print("Four final ZIPs validated, including corrected labels and UTF-8 text.")
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
