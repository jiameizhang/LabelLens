"""One-shot batch importer. A committed batch is the resume checkpoint."""
import csv
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
import app


def run(paths, db_path):
    failures = 0
    with closing(sqlite3.connect(db_path)) as db:
        db.row_factory = sqlite3.Row
        app.setup(db)
        for path in paths:
            try:
                if path.stat().st_size > 1500000:
                    raise ValueError("file too large")
                raw = path.read_bytes().decode("utf8")
                batch = app.ingest(db, raw)
                rows = app.load(db, batch)
                event = dict(status="ok", batch=batch, count=len(rows),
                             pending=sum(not r["final"] for r in rows))
            except (csv.Error, OSError, sqlite3.Error, ValueError) as err:
                failures += 1
                event = dict(status="error", reason=type(err).__name__)
            print(json.dumps(dict(file=path.name, **event)), flush=True)
    return int(bool(failures))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("python batch.py first.csv [second.csv ...]")
    sys.exit(run(map(Path,sys.argv[1:]), app.DB))
