"""Browserless cross-check of the standalone importer against the SQLite service.

Set NODE_BIN or put Node.js 18+ on PATH. No npm packages, network or real data.
"""
from contextlib import closing
import csv
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import unittest

import app
import bench_engine
from portable_rules import portable_rules

ROOT = Path(__file__).resolve().parent
NODE = os.environ.get("NODE_BIN") or shutil.which("node")
HARNESS = """
const fs=require('node:fs')
const input=JSON.parse(fs.readFileSync(0,'utf8'))
global.document={getElementById:id=>id==='portable-rules'?{textContent:JSON.stringify(input.rules)}:null}
global.window={}
require('./portable.js')
;(async()=>{
  const output=[]
  for (const crypto of [null,require('node:crypto').webcrypto]){
    window.crypto=crypto
    const cases=[]
    for(const params of input.cases){
      try { cases.push(await window.portableImport(params)) }
      catch(e){ cases.push({error:e.message}) }
    }
    output.push(cases)
  }
  process.stdout.write(JSON.stringify(output))
})().catch(e=>{ console.error(e); process.exitCode=1 })
"""


def client(cases):
    data = json.dumps(dict(rules=portable_rules(), cases=cases),ensure_ascii=False).encode()
    proc = subprocess.run([NODE, "-e", HARNESS], cwd=ROOT, input=data,
                          capture_output=True, timeout=45)
    if proc.returncode:
        raise AssertionError(proc.stderr.decode(errors="replace"))
    return json.loads(proc.stdout)


def service(cases):
    with closing(sqlite3.connect(":memory:")) as db:
        app.setup(db)
        answers = []
        for case in cases:
            batch = app.ingest(db, case["raw"], case.get("sample",10),
                               case.get("name","本地导入"), fmt=case.get("format","csv"))
            answers.append(dict(batch=batch, rows=app.load(db,batch)))
        return answers


@unittest.skipUnless(NODE, "Optional offline importer checks need Node.js 18+")
class PortableImport(unittest.TestCase):
    def compare(self, cases):
        expected = service(cases)
        for actual in client(cases):
            for got, want in zip(actual, expected, strict=True):
                self.assertNotIn("error", got)
                self.assertEqual(got["batch"], want["batch"])
                for a, b in zip(got["rows"], want["rows"], strict=True):
                    self.assertEqual(a,b)

    def test_parser_and_rules(self):
        stream = io.StringIO()
        writer = csv.DictWriter(stream, ["id","lang","text","label"])
        writer.writeheader()
        writer.writerows(json.loads((ROOT/"seed.json").read_text(encoding="utf8")))
        mixed = (
            '\ufeff 标签,编号,评论,语言\r\n'
            '优惠,标01,"🔥 折扣码, ""拼单""",中文\r\n'
            '物流,02,"Delivery\r\ncheck",英语\r\n'
            '售后,03,No quiero una devolución,西语\r\n'
            '商品属性,04,¿Qué talla?,es\r\n'
            '其他,05,¿Qué TALLA！,es\r\n'
            '物流,06,查ＴＲＡＣＫＩＮＧ号,zh\r\n'
            '售后,07,不要退款，查物流,zh\r\n'
            '其他,08,👀 ß strasse ﬂowers,EN\r\n'
            '优惠,09,CUPÓＮ,ES'
        )
        self.compare([
            dict(raw=stream.getvalue()), dict(raw=mixed),
            dict(raw='id\tlang\ttext\tlabel\nx\ten\t"ship\tit"\tdelivery\n',format='tsv'),
            dict(raw='id,lang,text,label\nx,en,"ship\tit",delivery\n'),
            dict(raw=bench_engine.workload(200),sample=33),
            dict(raw=stream.getvalue(),sample=100),
            dict(raw=stream.getvalue(),sample=0),
        ])

    def test_import_guards(self):
        base="id,lang,text,label\n"
        cases = [dict(raw=s) for s in [
            "", base, "id,text,lang,lang\nA,en,X,other", base+"x,zh,abc,de",
            base+"x,de,abc,other", base+"x,en,,other", base+'x,en,"missing,other',
            base+"x,en,a,other\nx,en,b,other", base+"x,en,abc,other,more",
            base+"x,en,"+"🤝"*1001+",other", base+"x,en,\ufffd,other",
            bench_engine.workload(2001), base+"x,en,"+"x"*1500000+",other",
        ]]
        cases.extend([dict(raw=base+"x,en,a,other",sample=-1),
                      dict(raw=base+"x,en,a,other",sample=0.1),
                      dict(raw=base+"x,en,a,other",name=" ")])
        for actual in client(cases):
            self.assertEqual(len(actual), len(cases))
            for row in actual:
                self.assertTrue(row.get("error"), row)

    def test_full_batch(self):
        self.compare([dict(raw=bench_engine.workload(2000),sample=19)])
