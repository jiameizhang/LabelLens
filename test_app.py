import json
import sqlite3
import unittest
from unittest.mock import patch
from app import setup, ingest, review, load
from quality import parse, triage
from judge import suggest


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        self.batch = setup(self.db)

    def test_demo(self):
        rows = load(self.db, self.batch)
        self.assertEqual(sum(not x["final"] for x in rows), 10)
        self.assertEqual(rows[5]["reason"], "ambiguous")
        self.assertEqual(rows[12]["reason"], "audit")

    def test_conflict(self):
        rows = parse("id,lang,text,label\n1,en, SIZE ,promo\n2,en,size,product")
        self.assertTrue(all(r["reason"] == "conflict" for r in triage(rows)))

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            ingest(self.db, "id,lang,text,label\nx,en,a,other\nx,en,b,other")

    def test_invalid(self):
        for row in ("x,en,,other", "x,xx,test,other", "x,en,test,bad"):
            with self.assertRaises(ValueError):
                parse("id,lang,text,label\n" + row)

    def test_persistence(self):
        review(self.db, self.batch, "C01", "delivery", "发货")
        self.assertEqual(load(self.db, setup(self.db))[0]["final"], "delivery")
        with self.assertRaises(ValueError):
            review(self.db, self.batch, "C01", "promo", "repeat")

    def test_guard(self):
        for item, label, note in [("C03", "promo", "auto"), ("C01", "invalid", "bad"), ("C02", "other", " ")]:
            with self.assertRaises(ValueError):
                review(self.db, self.batch, item, label, note)

    @patch.dict("os.environ", LABEL_MODEL="mock")
    @patch("judge.build_opener")
    def test_evidence(self, opener):
        response = opener.return_value.open.return_value.__enter__.return_value
        for evidence in ("refund", "invented"):
            msg = json.dumps(dict(label="refund", evidence=evidence))
            response.read.return_value = json.dumps(dict(choices=[dict(message=dict(content=msg))]))
            if evidence == "refund":
                self.assertEqual(suggest("refund please")["label"], "refund")
            else:
                with self.assertRaises(ValueError):
                    suggest("refund please")

    @patch.dict("os.environ", LABEL_MODEL="mock")
    @patch("judge.build_opener", side_effect=TimeoutError)
    def test_timeout(self, _):
        with self.assertRaises(ValueError):
            suggest("hello")
