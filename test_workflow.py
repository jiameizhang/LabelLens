"""End-to-end local handoff tests using synthetic records and throwaway SQLite."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import csv
from http.client import HTTPConnection
import io
import json
from pathlib import Path
import sqlite3
import tempfile
from threading import Barrier, Thread
import unittest
from unittest.mock import patch
import zipfile

import app


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        self.addCleanup(server.server_close)
        self.address = server.server_address
        self.host = f"127.0.0.1:{server.server_port}"
        settings = patch.multiple(app, DB=Path(tmp.name)/"workflow.sqlite", HOST=self.host)
        settings.start()
        self.addCleanup(settings.stop)
        quiet = patch.object(app.Handler, "log_message", lambda *args: None)
        quiet.start()
        self.addCleanup(quiet.stop)
        with closing(sqlite3.connect(app.DB)) as db:
            server.demo = app.setup(db)
        self.demo = server.demo
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .025}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)

    def call(self, path, **payload):
        with closing(HTTPConnection(*self.address, timeout=5)) as client:
            headers = {"Content-Type": "application/json", "Origin": "http://" + self.host}
            client.request("POST", path, json.dumps(payload, ensure_ascii=False).encode(), headers)
            response = client.getresponse()
            data = response.read()
            if response.getheader("Content-Type").startswith("application/zip"):
                self.assertIn("attachment", response.getheader("Content-Disposition"))
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    self.assertIsNone(z.testzip())
                    return response.status, {n: z.read(n) for n in z.namelist()}
            return response.status, json.loads(data)

    def post(self, path, expect=200, **payload):
        status, result = self.call(path, **payload)
        self.assertEqual(status, expect, str(result)[:300])
        if status != 200:
            self.assertTrue(result["error"])
        return result

    def test_preview_paste_import_and_resume(self):
        raw = "标签\t编号\t评论\t语言\n物流\tQ1\t退款何时到账？\t中文\n优惠\tQ2\t促销活动\tzh"
        start = self.post("/state")["batches"]
        preview = self.post("/preview", raw=raw, format="tsv", sample=0)
        self.assertEqual((preview["count"], preview["pending"]), (2, 1))
        self.post("/import", 400, raw=raw + "\n商品属性\tQ1\t材质\tzh", format="tsv")
        self.post("/import", 400, raw=raw, format="tsv", sample=101)
        self.assertEqual(self.post("/state")["batches"], start)
        data = self.post("/import", raw=raw, format="tsv", sample=0, name="从表格粘贴")
        batch = data["batch"]
        self.assertNotEqual(batch, self.demo)
        self.post("/review", batch=batch, id="Q1", label="refund", reviewer="甲",
                  category="标签误选", note="用户询问退款时效")
        csv_text = "id,lang,text,label\nQ1,zh,退款何时到账？,delivery\nQ2,zh,促销活动,promo"
        resumed = self.post("/import", raw=csv_text, sample=0)
        self.assertEqual(resumed["batch"], batch)
        self.assertEqual(resumed["rows"][0]["reviewer"], "甲")
        self.assertEqual(resumed["rows"][0]["revision"], 1)
        resampled = self.post("/import", raw=csv_text, sample=100)
        self.assertNotEqual(resampled["batch"], batch)
        self.assertEqual(resampled["rows"][0]["revision"], 0)
        self.assertEqual(resampled["rows"][1]["reason"], "audit")

    def test_escalation_reopening_and_final_export(self):
        batch = self.post("/import", raw="id,lang,text,label\nr,zh,我要退货,other\n"
                          "a,en,tracking link,delivery", sample=0)["batch"]
        self.post("/review", 400, batch=batch, id="a", label="refund", note="不能直接覆盖")
        self.post("/review", 400, batch=batch, id="r", label="refund",
                  category="确认原标", note="不一致的归因")
        decision = dict(batch=batch, id="r", reviewer="当班", action="escalate",
                        note="请求专家确认", revision=0)
        row = self.post("/review", **decision)["rows"][0]
        self.assertTrue(row["escalated"])
        self.assertIsNone(row["final"])
        decision["revision"] = 1
        self.post("/review", 400, **decision)
        self.assertEqual(self.post("/plan", batch=batch, minutes=120)["queue"]["optimized"], [])
        self.post("/export", 409, batch=batch, mode="final")
        partial = self.post("/export", batch=batch, mode="progress")
        pending = list(csv.DictReader(io.StringIO(partial["pending.csv"].decode("utf-8-sig"))))
        self.assertEqual([r["id"] for r in pending], ["r"])
        self.assertEqual(pending[0]["handoff"], "escalate")
        self.assertEqual(pending[0]["reviewer"], "当班")
        self.assertEqual(pending[0]["category"], "争议升级")
        self.assertEqual(json.loads(partial["completed.jsonl"])["id"], "a")
        self.assertEqual(json.loads(partial["manifest.json"])["counts"]["pending"], 1)
        row = self.post("/review", batch=batch, id="r", label="refund", note="明确退货",
                        category="标签误选", reviewer="专家", revision=1)["rows"][0]
        self.assertFalse(row["escalated"])
        self.assertEqual(row["history"][0]["reviewer"], "当班")
        for key, rev in (("a", 0), ("r", 2)):
            self.post("/review", batch=batch, id=key, action="reopen", note="重新抽审", revision=rev)
        self.post("/export", 409, batch=batch, mode="final")
        self.assertFalse(self.post("/export", batch=batch)["completed.jsonl"])
        self.assertEqual(set(self.post("/plan", batch=batch, minutes=5)["queue"]["optimized"]),
                         {"a", "r"})
        for key, rev, label in (("a", 1, "delivery"), ("r", 3, "refund")):
            self.post("/review", batch=batch, id=key, revision=rev, label=label,
                      reviewer="终审", note="按主诉审核")
        final = self.post("/export", batch=batch, mode="final")
        self.assertEqual(json.loads(final["manifest.json"])["counts"]["complete"], 2)
        audit = [json.loads(line) for line in final["audit.jsonl"].splitlines()]
        self.assertEqual([e["action"] for e in audit[0]["history"]],
                         ["escalate", "review", "reopen"])
        self.assertEqual(audit[0]["reviewer"], "终审")
        self.assertEqual(len(final["completed.jsonl"].splitlines()), 2)

    def test_final_labels_must_agree_for_normalized_text(self):
        batch = self.post("/import", raw="id,lang,text,label\n1,en,REFUND!,refund\n"
                          "2,en,refund,delivery")["batch"]
        for key, label in (("1", "refund"), ("2", "delivery")):
            state = self.post("/review", batch=batch, id=key, note="核对", label=label)
        self.assertEqual(set(state["conflicts"]), {"1", "2"})
        self.post("/export", 409, batch=batch, mode="final")
        progress = self.post("/export", batch=batch, mode="progress")
        self.assertFalse(progress["completed.jsonl"])
        self.assertIn("同文终标冲突待处理", progress["report.html"].decode())
        pending = list(csv.DictReader(io.StringIO(progress["pending.csv"].decode("utf-8-sig"))))
        self.assertEqual([p["handoff"] for p in pending], ["reconcile", "reconcile"])
        self.assertEqual(json.loads(progress["manifest.json"])["holds"]["reconcile"], 2)
        resolved = self.post("/review", batch=batch, id="2", revision=1, label="refund",
                             note="统一同文标签", category="标签误选")
        self.assertFalse(resolved["conflicts"])
        out = self.post("/export", batch=batch, mode="final")
        self.assertEqual({json.loads(x)["label"] for x in out["completed.jsonl"].splitlines()},
                         {"refund"})

    def test_concurrent_writers_cannot_overwrite(self):
        batch = self.post("/import", raw="id,lang,text,label\n1,en,refund,other")["batch"]
        start = Barrier(2, timeout=4)

        def write(actor):
            start.wait()
            return self.call("/review", batch=batch, id="1", note=actor, reviewer=actor,
                             label="refund", revision=0)

        with ThreadPoolExecutor(2) as pool:
            replies = list(pool.map(write, ["甲", "乙"]))
        self.assertEqual(sorted(status for status, _ in replies), [200, 409])
        row = self.post("/state", batch=batch)["rows"][0]
        self.assertEqual(row["revision"], 1)
        self.assertFalse(row["history"])
        self.assertEqual(row["reviewer"], next(r["rows"][0]["reviewer"]
                                               for s, r in replies if s == 200))

    def test_v1_compatibility_preserves_original_decisions(self):
        old_id = "a1b2c3d4e5f678901234"
        data = [dict(id="XYZ", lang="zh", text="退货", label="promo", reason="mismatch",
                     final=None, suggestion="refund", version="rules-1.1", evidence={})]
        # Open an actual v1-only schema, with no metadata or decisions tables.
        with patch.object(app, "DB", app.DB.with_name("legacy.sqlite")):
            with closing(sqlite3.connect(app.DB)) as db:
                db.executescript("""
                    CREATE TABLE batches(id TEXT PRIMARY KEY, data TEXT);
                    CREATE TABLE history(batch TEXT,item TEXT,label TEXT,note TEXT,reviewed_at TEXT);
                    CREATE TABLE reviews(batch TEXT,item TEXT,label TEXT,note TEXT,
                        reviewed_at TEXT DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(batch,item));
                """)
                with db:
                    db.execute("INSERT INTO batches VALUES (?,?)", (old_id, json.dumps(data)))
                    db.execute("INSERT INTO history VALUES (?,'XYZ','other','旧初审','2025-01-01')",
                               (old_id,))
                    db.execute("INSERT INTO reviews VALUES (?,'XYZ','refund','旧更正','2025-01-02')",
                               (old_id,))
                app.setup(db)
            state = self.post("/state", batch=old_id)
            self.assertIn(old_id, [x["id"] for x in state["batches"]])
            self.assertEqual(state["rows"][0]["revision"], 2)
            self.assertEqual(state["rows"][0]["final"], "refund")
            self.post("/review", 409, batch=old_id, id="XYZ", note="并发旧版", label="refund")
            self.post("/review", batch=old_id, id="XYZ", note="再次确认", label="refund", revision=2)
            with closing(sqlite3.connect(app.DB)) as db:
                app.setup(db)
                self.assertEqual(db.execute("SELECT note FROM reviews").fetchone()[0], "旧更正")
            audit = json.loads(self.post("/export", batch=old_id, mode="final")["audit.jsonl"])
            self.assertEqual([x["note"] for x in audit["history"]], ["旧初审", "旧更正"])
            self.assertEqual(audit["note"], "再次确认")
            self.assertEqual(audit["revision"], 3)
