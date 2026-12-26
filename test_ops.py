import sqlite3
import unittest
from unittest.mock import patch
from app import setup, load, review
from evaluate import plan, replay
from judge import suggest


class Ops(unittest.TestCase):
    def test_revision(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        b = setup(db)
        review(db,b,"C01","other","first")
        review(db,b,"C01","delivery","fix",1)
        with self.assertRaises(ValueError):
            review(db,b,"C01","other","stale",1)
        row = load(db,b)[0]
        self.assertEqual(row["history"][0]["note"],"first")
        self.assertEqual(row["final"],"delivery")

    def test_budget(self):
        rows = [dict(id=i,reason=x) for i,x in enumerate(["unknown","conflict","mismatch"])]
        self.assertEqual(plan(rows,2)["optimized"],[1,2])
        self.assertEqual(plan(rows,0)["optimized"],[])
        self.assertEqual(replay()["summary"]["all"]["total"],30)

    @patch.dict("os.environ", LABEL_MODEL="mock")
    @patch("judge.complete")
    def test_tool(self,complete):
        call = {"tool_calls":[{"id":"1","function":{"name":"lookup_guide","arguments":'{"label":"refund"}'}}]}
        complete.side_effect = [call,{"content":'{"label":"refund","evidence":"return"}'}]
        self.assertEqual(suggest("return")["trace"],["refund"])
        complete.side_effect = [call]*3
        with self.assertRaises(ValueError):
            suggest("return")
        call["tool_calls"][0]["function"]["name"]="write"
        complete.side_effect = [call]
        with self.assertRaises(ValueError):
            suggest("return")
