from contextlib import closing
from pathlib import Path
import sqlite3
import unittest

import app
import build_ui


class ReleaseTests(unittest.TestCase):
    def test_page_reproducible(self):
        self.assertEqual(build_ui.build(), Path(__file__).with_name("index.html").read_text(encoding="utf8"))
        self.assertNotIn("demo.csv", build_ui.build())

    def test_recall_atomic_and_protected(self):
        with closing(sqlite3.connect(":memory:")) as db:
            batch = app.setup(db)
            rows = app.load(db,batch)
            ids = [x["id"] for x in rows if x["lang"]=="zh" and x["reason"]=="pass"]
            self.assertGreater(len(ids),1)
            with self.assertRaises(app.Conflict):
                app.expand(db,batch,"zh",ids[:1],"qa","test")
            self.assertEqual(rows,app.load(db,batch))
            app.expand(db,batch,"zh",ids,"qa","test")
            new = app.load(db,batch)
            self.assertEqual(ids,[x["id"] for x in new if x["reopened"]])
            self.assertTrue(all(not x["final"] for x in new if x["id"] in ids))
            with self.assertRaises(app.Conflict):
                app.expand(db,batch,"zh",ids,"qa","test")
            app.review(db,batch,ids[0],"product","checked",1)
            row = next(x for x in app.load(db,batch) if x["id"]==ids[0])
            self.assertEqual(row["history"][0]["category"],"扩大复核")
