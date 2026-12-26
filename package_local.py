"""Reproducible file selection for a clean local handoff, no user database."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile
from build_ui import build

ROOT = Path(__file__).resolve().parent
FILES = """
app.py batch.py bench_engine.py browser_test.py build_ui.py challenge.csv
delivery.py evaluate.py index.html judge.py launcher.py layout.html n8n-manual.json
quality.py seed.json smoke.cjs start.cmd ui.css ui.js README.md README.en.md ROADMAP.md DEMO.md
RULES.md DELIVERY.md START.md desktop.png mobile.png standalone.png package_local.py
test_app.py test_batch.py test_delivery.py test_engine.py test_http.py test_launcher.py
test_ops.py test_workflow.py test_release.py test_entrypoints.py
layout.html.in casefold.json portable.js portable_rules.py portable_store.js portable_export.js
portable_checkpoint.js test_portable.py test_portable_export.cjs test_checkpoint.cjs
""".split()
TOP = "LabelLens-2.1"
target = ROOT.parent/(TOP+".zip")


def release():
    if (ROOT/"index.html").read_text(encoding="utf8") != build():
        raise RuntimeError("Run python build_ui.py")
    with zipfile.ZipFile(target, "w",zipfile.ZIP_DEFLATED) as z:
        for name in FILES + ["使用说明.txt"]:
            z.write(ROOT/name,TOP+"/core/"+name)
        for name in ("使用说明.txt","index.html"):
            z.write(ROOT/name,TOP+"/"+name)
        starter = [
            "@echo off", "chcp 65001 >nul",
            'if not exist "%~dp0core\\start.cmd" goto missing',
            'call "%~dp0core\\start.cmd" %1',
            "exit /b %errorlevel%", ":missing",
            "echo 请先完整解压整个文件夹，再双击 start.cmd。也可用浏览器单独打开 index.html。",
            "pause", "exit /b 1", ""
        ]
        z.writestr(TOP+"/start.cmd","\r\n".join(starter))
    with zipfile.ZipFile(target) as z, tempfile.TemporaryDirectory() as tmp:
        assert z.testzip() is None
        assert all("sqlite" not in name for name in z.namelist())
        z.extractall(tmp)
        core = Path(tmp)/TOP/"core"
        subprocess.run([sys.executable,"-X","utf8","-m","unittest","-q"],cwd=core,check=True)
        if os.environ.get("NODE_BIN"):
            for test in ("test_portable_export.cjs", "test_checkpoint.cjs"):
                subprocess.run([os.environ["NODE_BIN"],test],cwd=core,check=True)
        target.with_suffix(".html").write_bytes((core/"index.html").read_bytes())
        print(target.name, target.stat().st_size, "bytes; verified",len(z.namelist()),"files")


if __name__=="__main__":
    release()
