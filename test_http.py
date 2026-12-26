from http.client import HTTPConnection
import json
from pathlib import Path
import sqlite3
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch
import app


class HttpTest(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, "DB", Path(tmp)/"db"), app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler) as server:
            db = sqlite3.connect(app.DB)
            server.demo = app.setup(db)
            db.close()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            conn = HTTPConnection(*server.server_address, timeout=4)
            headers = {"Host": app.HOST, "Origin": "http://" + app.HOST, "Content-Type": "application/json"}
            try:
                conn.request("GET", "/", headers=headers)
                self.assertIn(b"LabelLens", conn.getresponse().read())
                def post(path, **payload):
                    conn.request("POST", path, json.dumps(payload), headers)
                    res = conn.getresponse()
                    self.assertEqual(res.status, 200)
                    return json.loads(res.read())
                batch = post("/import", raw="id,lang,text,label\n1,en,refund,other")["batch"]
                post("/review", batch=batch, id="1", label="refund", note="explicit")
                self.assertEqual(post("/state", batch=batch)["rows"][0]["final"], "refund")
            finally:
                conn.close()
                server.shutdown()
                thread.join()
