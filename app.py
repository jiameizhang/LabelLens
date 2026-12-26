"""Single-operator review service. Bind to loopback only."""
import argparse
from contextlib import closing
import csv
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import sqlite3
import webbrowser

from delivery import build_bundle
from evaluate import plan
from judge import suggest
from quality import LABELS, VERSION, parse, triage, normalize, _group_key

ROOT = Path(__file__).resolve().parent
DB = ROOT / "reviews.sqlite"
HOST = "127.0.0.1:8765"
WORKSPACE = hashlib.sha256(os.path.normcase(str(ROOT)).encode()).hexdigest()[:16]
CATEGORIES = ("确认原标", "标签误选", "语义歧义", "规则缺口", "上下文不足", "其他", "争议升级", "重新核查")


class Conflict(ValueError):
    pass


def field(value, limit, title):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit:
        raise ValueError(f"{title}需填写 1–{limit} 个字符")
    return value.strip()


def import_rows(raw, sample=10, fmt="csv"):
    if not isinstance(raw, str) or len(raw.encode()) > 1_500_000:
        raise ValueError("每批最多 1.5 MB，请拆分后导入")
    if fmt == "tsv":
        stream = io.StringIO()
        csv.writer(stream).writerows(csv.reader(io.StringIO(raw), delimiter="\t", strict=True))
        raw = stream.getvalue()
    elif fmt != "csv":
        raise ValueError("仅支持 CSV 或表格粘贴")
    return list(triage(parse(raw), sample=sample))


def ingest(db, raw, sample=10, name="本地导入", fmt="csv", demo=False):
    name = field(name, 64, "批次名")
    rows = import_rows(raw, sample, fmt)
    # Hash canonical business fields only. Do not merge real work with training data.
    body = [[r[k] for k in ("id", "lang", "text", "label")] for r in rows]
    batch = hashlib.sha256(json.dumps([VERSION, sample, demo, body]).encode()).hexdigest()[:20]
    with db:
        db.execute("INSERT OR IGNORE INTO batches VALUES (?,?)",
                   (batch, json.dumps(rows, ensure_ascii=False)))
        db.execute("INSERT OR IGNORE INTO metadata(batch,name,sample) VALUES (?,?,?)",
                   (batch, name, sample))
    return batch


def setup(db):
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS history(
            batch TEXT, item TEXT, label TEXT, note TEXT, reviewed_at TEXT);
        CREATE TABLE IF NOT EXISTS batches(id TEXT PRIMARY KEY, data TEXT);
        CREATE TABLE IF NOT EXISTS reviews(
            batch TEXT, item TEXT, label TEXT, note TEXT,
            reviewed_at TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(batch,item));
        CREATE TABLE IF NOT EXISTS metadata(
            batch TEXT PRIMARY KEY, name TEXT, sample INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS decisions(
            batch TEXT NOT NULL, item TEXT NOT NULL, rev INTEGER NOT NULL, action TEXT,
            label TEXT, category TEXT, note TEXT, reviewer TEXT, stamp TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(batch,item,rev));
    """)
    stream = io.StringIO()
    writer = csv.DictWriter(stream, ["id","lang","text","label"])
    writer.writeheader()
    writer.writerows(json.loads((ROOT/"seed.json").read_text(encoding="utf8")))
    return ingest(db, stream.getvalue(), name="直播购物 · 多语言训练场", demo=True)


def load(db, batch):
    db.row_factory = sqlite3.Row
    record = db.execute("SELECT data FROM batches WHERE id=?", (batch,)).fetchone()
    if not record:
        raise ValueError("批次不存在，请重新选择")
    rows = json.loads(record[0])
    events = {}
    # v1 history remains read-only, latest review follows historical entries.
    for table in ("history", "reviews"):
        for old in db.execute(f"SELECT * FROM {table} WHERE batch=? ORDER BY rowid", (batch,)):
            events.setdefault(old["item"], []).append(dict(old, action="review", reviewer="旧版"))
    for e in db.execute("SELECT *,stamp AS reviewed_at FROM decisions WHERE batch=? ORDER BY item,rev", (batch,)):
        events.setdefault(e["item"], []).append(dict(e))
    for row in rows:
        seq = events.get(row["id"], [])
        row.update(history=seq[:-1], revision=len(seq), reopened=False, escalated=False)
        if seq:
            latest = seq[-1]
            action = latest["action"]
            row.update(final=latest["label"], note=latest["note"], reviewer=latest["reviewer"],
                       category=latest.get("category"), action=action, stamp=latest["reviewed_at"],
                       reopened=action=="reopen", escalated=action=="escalate")
            if action == "review":
                row["reviewed_at"] = latest["reviewed_at"]
    return rows


def review(db, batch, item, label, note, revision=0, reviewer="本地用户", category="其他", action="review"):
    reviewer = field(reviewer, 40, "复核人")
    note = field(note, 300, "依据")
    if action not in ("review", "escalate", "reopen") or (action=="review" and category not in CATEGORIES):
        raise ValueError("操作或原因无效")
    if action == "review" and label not in LABELS:
        raise ValueError("请选择最终标签")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = next((x for x in load(db, batch) if x["id"] == item), None)
        if not row or type(revision) is not int or revision != row["revision"]:
            raise Conflict("该记录已变更。请刷新后核对最新决定。")
        if action == "reopen":
            if not row["final"]:
                raise ValueError("只能重开已完成的记录")
            label, category = None, "重新核查"
        elif action == "escalate":
            if row["final"] or row["escalated"]:
                raise ValueError("请先重开已完成记录，或处理已有争议")
            label, category = None, "争议升级"
        elif row["reason"] == "pass" and row["final"] and not revision:
            raise ValueError("请先重开自动通过的记录")
        elif category in ("争议升级", "重新核查") or (category == "确认原标" and label != row["label"]):
            raise ValueError("请检查改标原因")
        db.execute("""INSERT INTO decisions(batch,item,rev,action,label,category,note,reviewer)
                      VALUES (?,?,?,?,?,?,?,?)""",
                   (batch,item,revision+1,action,label,category,note,reviewer))


def inconsistent(rows):
    groups = {}
    for r in rows:
        if r["final"]:
            groups.setdefault(_group_key(normalize(r["text"])), set()).add(r["final"])
    return [r["id"] for r in rows if r["final"] and len(groups[_group_key(normalize(r["text"]))]) > 1]


def expand(db, batch, lang, ids, reviewer, note):
    """Recall an explicitly confirmed set of automatic passes as one transaction."""
    reviewer = field(reviewer,40,"复核人")
    note = field(note,300,"扩检依据")
    if lang not in ("zh","en","es") or not isinstance(ids,list) or not ids:
        raise ValueError("请选择包含自动通过记录的语言")
    with db:
        db.execute("BEGIN IMMEDIATE")
        candidates = [r for r in load(db,batch) if r["lang"] == lang
                      and r["reason"]=="pass" and r["final"] and r["revision"]==0]
        if [x["id"] for x in candidates] != ids:
            raise Conflict("待扩检范围已改变，请刷新后重新确认")
        db.executemany("""INSERT INTO decisions(batch,item,rev,action,label,category,note,reviewer)
                          VALUES (?,?,1,'reopen',NULL,'扩大复核',?,?)""",
                       [(batch,r["id"],note,reviewer) for r in candidates])


def snapshot(db,batch,demo):
    rows = load(db,batch)
    batches = [dict(b) for b in db.execute("""
        SELECT b.id, m.name, m.sample, m.created FROM batches b
        LEFT JOIN metadata m ON m.batch=b.id ORDER BY b.rowid DESC""")]
    return dict(batch=batch, demo=demo, rows=rows, labels=LABELS, model=bool(os.getenv("LABEL_MODEL")),
                batches=batches, conflicts=inconsistent(rows))


def export_bundle(rows, batch, mode):
    if mode not in ("progress","final"):
        raise ValueError("请指定导出用途")
    if mode=="final" and (any(not r["final"] for r in rows) or inconsistent(rows)):
        raise Conflict("仍有待处理样本或同文终标冲突，只能导出交接包")
    return build_bundle(batch,rows)


class Handler(BaseHTTPRequestHandler):
    def send(self, data, status=200, mime="application/json", filename=None):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime if filename else mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") != HOST:
            return self.send_error(403)
        if self.path == "/health":
            return self.send(dict(service="LabelLens", api="review/v1", workspace=WORKSPACE))
        if self.path in ("/","/index.html","/layout.html"):
            return self.send((ROOT/"index.html").read_bytes(),mime="text/html")
        self.send_error(404)

    def do_POST(self):
        if (self.headers.get("Host") != HOST or self.headers.get("Origin") != "http://" + HOST
                or self.headers.get_content_type() != "application/json"):
            return self.send({"error":"请从启动器打开的本机页面访问"},403)
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= 4_000_000:
                raise ValueError("请求为空或过大，请拆分文件")
            payload = json.loads(self.rfile.read(n))
            if not isinstance(payload,dict):
                raise ValueError("请求格式错误")
            with closing(sqlite3.connect(DB)) as db:
                db.row_factory = sqlite3.Row
                batch = payload.get("batch") or self.server.demo
                if self.path in ("/preview","/import"):
                    opts = dict(sample=payload.get("sample",10), fmt=payload.get("format","csv"))
                    if self.path=="/preview":
                        rows = import_rows(payload["raw"],**opts)
                        return self.send(dict(count=len(rows),pending=sum(not r["final"] for r in rows),first=rows[:3]))
                    batch = ingest(db,payload["raw"],name=payload.get("name","本地导入"),**opts)
                elif self.path == "/review":
                    review(db, batch, payload["id"], payload.get("label"), payload["note"], payload.get("revision",0),
                           payload.get("reviewer","本地用户"),payload.get("category","其他"),payload.get("action","review"))
                elif self.path == "/expand":
                    expand(db,batch,payload["lang"],payload["ids"],payload["reviewer"],payload["note"])
                elif self.path == "/plan":
                    return self.send(dict(queue=plan([r for r in load(db,batch) if not r["escalated"]],payload["minutes"])))
                elif self.path == "/export":
                    mode = payload.get("mode","progress")
                    data = export_bundle(load(db,batch), batch, mode)
                    return self.send(data,mime="application/zip",filename=f"LabelLens-{batch}-{mode}.zip")
                elif self.path == "/suggest":
                    for row in load(db, batch):
                        if row["id"] == payload["id"] and not row["final"]:
                            return self.send(suggest(row["text"]))
                    raise ValueError("无待复核样本")
                elif self.path != "/state":
                    return self.send({"error":"未知接口"},404)
                self.send(snapshot(db,batch,self.server.demo))
        except Conflict as exc:
            self.send({"error":str(exc)},409)
        except (KeyError, TypeError, AttributeError, ValueError, csv.Error, sqlite3.Error) as exc:
            self.send({"error":str(exc) if type(exc) is ValueError else "格式错误或数据库忙，请检查后重试"},400)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--port",default=8765,type=int)
    cli.add_argument("--no-browser",action="store_true")
    args = cli.parse_args()
    with ThreadingHTTPServer(("127.0.0.1",args.port),Handler) as server:
        HOST = f"127.0.0.1:{server.server_port}"
        with closing(sqlite3.connect(DB)) as conn:
            server.demo = setup(conn)
        print("http://"+HOST,flush=True)
        if not args.no_browser:
            webbrowser.open("http://"+HOST)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
