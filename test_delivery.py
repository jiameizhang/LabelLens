import csv
import hashlib
import io
import json
import unittest
import zipfile

from delivery import build_bundle
from quality import triage


def unpack(rows, batch="batch-cn"):
    with zipfile.ZipFile(io.BytesIO(build_bundle(batch, rows))) as z:
        return {name: z.read(name) for name in z.namelist()}


def as_csv(data):
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline="")))


def as_jsonl(data):
    return [json.loads(line) for line in data.splitlines()]


def sample(key, **overrides):
    row = dict(id=key, text="这件什么颜色", label="product", lang="zh",
               final="product", reason="pass", version="v2")
    return dict(row, **overrides)


class Handoff(unittest.TestCase):
    def test_reviewed_pending_and_reopened(self):
        rows = [
            sample("临-01"),
            sample("临-02", text="我要退款", reason="mismatch", final="refund",
                   category="主诉不符", reviewed_at="2026-01-01", reviewer="复核组",
                   history=[{"label": "other", "note": "旧结论"}], note="复核备注"),
            sample("临-03", text="Can I exchange?", lang="en", reason="unknown", final=None),
            sample("临-04", reopened=True, reviewed_at="2026-01-01", final="refund"),
        ]
        files = unpack(rows)
        self.assertEqual(as_jsonl(files["audit.jsonl"]), rows)
        done = as_jsonl(files["completed.jsonl"])
        self.assertEqual(done, as_csv(files["completed.csv"]))
        self.assertEqual(done[1], dict(id="临-02", lang="zh", text="我要退款", label="refund"))
        pending = as_csv(files["pending.csv"])
        self.assertEqual([x["id"] for x in pending], ["临-03", "临-04"])
        self.assertEqual({r["id"] for r in done}, {"临-01", "临-02"})
        manifest = json.loads(files["manifest.json"])
        self.assertEqual(manifest["counts"],
                         dict(total=4, pending=2, auto=1, human=1, changed=1, complete=2))
        self.assertEqual(manifest["languages"]["en"]["pending"], 1)
        for name, digest in manifest["sha256"].items():
            self.assertEqual(hashlib.sha256(files[name]).hexdigest(), digest)
        report = files["report.html"].decode()
        self.assertIn("主诉不符", report)
        for sensitive in ("复核组", "复核备注", "我要退款", "旧结论"):
            self.assertNotIn(sensitive, report)

    def test_sheet_safety_and_lossless_json(self):
        for text in ('=1,"two"\nthree', "@x", "+y", " -z", "\t\u200b=1", "\ufeff＠abc"):
            with self.subTest(text=text):
                files = unpack([sample(text, text=text),
                                sample("pending", text=text, final=None)])
                self.assertEqual(as_jsonl(files["completed.jsonl"])[0]["text"], text)
                self.assertEqual(as_csv(files["completed.csv"])[0]["id"], "'" + text)
                self.assertEqual(as_csv(files["pending.csv"])[0]["text"], "'" + text)

    def test_html_escaping(self):
        marker = "<img src=x>"
        files = unpack([sample("x", final="promo", reviewed_at="today",
                               category=marker, reason=marker, version=marker)], batch=marker)
        html = files["report.html"].decode()
        self.assertNotIn(marker, html)
        self.assertIn("&lt;img src=x&gt;", html)

    def test_empty_partitions(self):
        queued = unpack([sample("x", reason="unknown", final=None)])
        self.assertFalse(queued["completed.jsonl"])
        self.assertEqual(as_csv(queued["completed.csv"]), [])
        done = unpack([sample("x")])
        self.assertEqual(as_csv(done["pending.csv"]), [])
        self.assertIn("复核队列已清空", done["report.html"].decode())

    def test_validation_failures(self):
        for rows in ([], [{}], [sample("x"), sample("x")], [sample("x", final="oops")],
                     [sample("x", text="  ")], [sample("x", history=[object()])]):
            with self.assertRaises(ValueError):
                unpack(rows)

    def test_engine_contract(self):
        files = unpack(triage([dict(id="t1", text="退货", lang="zh", label="delivery")]))
        self.assertEqual(as_csv(files["pending.csv"])[0]["id"], "t1")
        self.assertFalse(files["completed.jsonl"])

    def test_unconfirmed_decision_not_released(self):
        files = unpack([sample("1", reason="audit", final="product"),
                        sample("2", reason="pass", final="promo")])
        self.assertFalse(files["completed.jsonl"])
        self.assertEqual(len(as_csv(files["pending.csv"])), 2)
