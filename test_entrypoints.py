"""Guard against shipping a source template, a stale UI or user records."""
from contextlib import closing
from html.parser import HTMLParser
from http.client import HTTPConnection
import json
from pathlib import Path
import sqlite3
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

import app
import build_ui


ROOT = Path(__file__).resolve().parent


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.ids = {}
        self.seed = []
        self.external = []
        self.help_text = []
        self.parents = []
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        key = attributes.get("id")
        if key:
            self.ids.setdefault(key, []).append(attributes)
        if tag == "script" and attributes.get("src"):
            self.external.append(attributes["src"])
        if tag == "link" and attributes.get("rel") == "stylesheet":
            self.external.append(attributes.get("href"))
        if tag not in {"area", "base", "br", "col", "embed", "hr", "img", "input",
                       "link", "meta", "param", "source", "track", "wbr"}:
            self.parents.append((tag, attributes))

    def handle_endtag(self, tag):
        for i in range(len(self.parents) - 1, -1, -1):
            if self.parents[i][0] == tag:
                del self.parents[i:]
                break

    def handle_data(self, data):
        for _, attributes in self.parents:
            if attributes.get("id") == "seed":
                self.seed.append(data)
            if attributes.get("id") == "boot-help" and not any(
                    "hidden" in parent or parent.get("aria-hidden") == "true"
                    for _, parent in self.parents):
                self.help_text.append(data)


class Entrypoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = (ROOT / "index.html").read_text(encoding="utf8")
        cls.page = Page(cls.text)

    def test_all_launchable_pages_are_identical_and_current(self):
        # package_local.py runs the same suite against the extracted core.
        directory = ROOT.parent if ROOT.name == "core" else ROOT
        names = {p.name for p in ROOT.glob("*.html")}
        self.assertTrue({"layout.html", "index.html"}.issubset(names))
        self.assertTrue((directory / "index.html").is_file())
        self.assertTrue((ROOT / "layout.html.in").is_file())
        for entry in directory.rglob("*.html"):
            with self.subTest(page=entry.relative_to(directory)):
                self.assertEqual(entry.read_text(encoding="utf8"), self.text)
        self.assertEqual(self.text, build_ui.build())
        self.assertIn((ROOT / "ui.js").read_text(encoding="utf8").strip(), self.text)
        self.assertIn((ROOT / "ui.css").read_text(encoding="utf8").strip(), self.text)
        self.assertFalse(self.page.external, "Offline mode must inline scripts and style")
        self.assertNotRegex(self.text, r"/\*(STYLE|SEED|CLIENT)\*/")
        for key in ("work", "sop", "sopbar", "metrics", "detail", "list", "seed"):
            self.assertEqual(len(self.page.ids.get(key, [])), 1, key)

    def test_static_help_is_visible_without_script_execution(self):
        self.assertEqual(len(self.page.ids.get("boot-help", [])), 1)
        text = " ".join(self.page.help_text).strip()
        self.assertTrue(text, "A failed or blocked script cannot fill this message")
        self.assertRegex(text, r"JavaScript|脚本|浏览器|预览")
        self.assertRegex(text, r"start\.cmd|启动器|Chrome|Edge")

    def test_only_pristine_training_examples_are_embedded(self):
        seed = json.loads("".join(self.page.seed))
        self.assertEqual(seed["batch"], seed["demo"])
        self.assertEqual([b["id"] for b in seed["batches"]], [seed["batch"]])
        self.assertFalse(seed["model"])
        self.assertFalse(seed["batches"][0]["created"])
        source = json.loads((ROOT / "seed.json").read_text(encoding="utf8"))
        self.assertTrue(source)
        self.assertEqual([{k: row[k] for k in ("id","lang","text","label")}
                          for row in seed["rows"]], source)
        for row in seed["rows"]:
            self.assertFalse(any(row.get(k) for k in
                                 ("revision", "reviewer", "note", "history", "reviewed_at")))
        # A local database may already contain reviewed and imported records.
        # A build must be independent of both, including labels from the demo.
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, "DB", Path(tmp)/"db"):
            with closing(sqlite3.connect(app.DB)) as db:
                demo = app.setup(db)
                target = next(row for row in app.load(db, demo) if not row["final"])
                app.review(db, demo, target["id"], "other", "CANARY_REVIEW_359")
                app.ingest(db, "id,lang,text,label\ncanary,en,CANARY_OPS_912,other")
            rebuilt = build_ui.build()
            self.assertNotIn("CANARY_", rebuilt)
            self.assertEqual(rebuilt, self.text)

    def test_http_aliases_serve_only_rendered_html(self):
        with app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler) as server, \
                patch.object(app, "HOST", f"127.0.0.1:{server.server_port}"), \
                patch.object(app.Handler, "log_message", lambda *args: None):
            thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .025},
                            daemon=True)
            thread.start()
            try:
                for path in ("/", "/index.html", "/layout.html", "/layout.html.in"):
                    with self.subTest(path=path), closing(
                            HTTPConnection(*server.server_address, timeout=5)) as client:
                        client.request("GET", path)
                        response = client.getresponse()
                        if path.endswith(".in"):
                            self.assertEqual(response.status, 404)
                        else:
                            self.assertEqual(response.status, 200)
                            self.assertTrue(response.getheader("Content-Type").startswith("text/html"))
                            self.assertEqual(response.read().decode("utf8").replace("\r\n", "\n"),
                                             self.text)
            finally:
                server.shutdown()
                thread.join(2)
