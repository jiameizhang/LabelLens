"""Build one offline-capable page with synthetic seed data only."""
from pathlib import Path
import json
import sqlite3
from contextlib import closing

import app
from portable_rules import portable_rules

ROOT = Path(__file__).resolve().parent


def build():
    with closing(sqlite3.connect(":memory:")) as db:
        demo = app.setup(db)
        seed = app.snapshot(db, demo, demo)
    seed["model"] = False
    seed["batches"][0]["created"] = None
    text = (ROOT/"layout.html.in").read_text(encoding="utf8")
    for key, filename in {"STYLE": "ui.css", "CLIENT": "ui.js", "IMPORT": "portable.js",
                          "EXPORT": "portable_export.js", "STORE": "portable_store.js",
                          "CHECKPOINT": "portable_checkpoint.js"}.items():
        source = (ROOT/filename).read_text(encoding="utf8")
        closing_tag = "</style" if key == "STYLE" else "</script"
        if closing_tag in source.lower():
            raise ValueError(f"Unsafe inline markup in {filename}")
        text = text.replace(f"/*{key}*/", source)
    for key, value in (("SEED", seed), ("RULES", portable_rules())):
        text = text.replace(f"/*{key}*/", json.dumps(value, ensure_ascii=False).replace("<", "\\u003c"))
    return text


if __name__ == "__main__":
    page = build()
    for name in ("index.html", "layout.html"):
        (ROOT/name).write_text(page, encoding="utf8")
    if ROOT.name == "core":
        (ROOT.parent/"index.html").write_text(page, encoding="utf8")
