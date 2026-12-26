from pathlib import Path
import tempfile
import unittest
import sqlite3
import contextlib
import io
import app
import batch
from evaluate import replay


class BatchTest(unittest.TestCase):
    def test_resume(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            db = Path(tmp)/"run.sqlite"
            good = Path(tmp)/"sample.csv"
            good.write_text("id,lang,text,label\nx,en,refund,delivery",encoding="utf8")
            self.assertEqual(batch.run([good,Path(tmp)/"absent.csv"],db),1)
            with contextlib.closing(sqlite3.connect(db)) as c:
                c.row_factory = sqlite3.Row
                key=app.ingest(c,good.read_text())
                app.review(c,key,"x","refund","confirmed")
                self.assertEqual(batch.run([good],db),0)
                self.assertEqual(app.load(c,key)[0]["final"],"refund")

    def test_regression(self):
        self.assertEqual(replay(10,False)["summary"]["all"]["missed"],["E04","S04","Z04"])
        self.assertEqual(replay()["summary"]["all"]["missed"],[])
        self.assertEqual(replay()["strategies"]["optimized"]["captured"],9)
