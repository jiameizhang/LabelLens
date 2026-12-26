"""Windows desktop entrypoint. Never bind beyond the IPv4 loopback interface."""
import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import webbrowser

ROOT = Path(__file__).resolve().parent
WORKSPACE = hashlib.sha256(os.path.normcase(str(ROOT)).encode("utf-8")).hexdigest()[:16]
LOOPBACK = "127.0.0.1"
PORTS = range(8765, 8785)


def is_ready(port):
    """A listener belongs to this workspace only if the complete handshake matches."""
    conn = http.client.HTTPConnection(LOOPBACK, port, timeout=0.5)
    try:
        conn.request("GET", "/health")
        response = conn.getresponse()
        if response.status != 200:
            return False
        data = json.loads(response.read(2048))
        if not isinstance(data, dict) or data.get("service") != "LabelLens" or data.get("workspace") != WORKSPACE:
            return False
        # An already running desktop server may still use the old product-version handshake.
        if "api" in data:
            return data["api"] == "review/v1"
        legacy = str(data.get("version", "")).split(".")
        return len(legacy) == 2 and legacy[0] == "2" and legacy[1] in {"0", "1"}
    except (OSError, http.client.HTTPException, ValueError):
        return False
    finally:
        conn.close()


def choose_port(ports):
    """Prefer a healthy existing instance, even after a lower port was released."""
    free_port = None
    for port in ports:
        with socket.socket() as probe:
            try:
                probe.bind((LOOPBACK, port))
            except OSError:
                if is_ready(port):
                    return port, True
            else:
                if free_port is None:
                    free_port = port
    if free_port is None:
        raise RuntimeError("本机 8765–8784 端口均不可用。请关闭其他占用端口的应用后重试。")
    return free_port, False


def wait_ready(child, port, timeout=18):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if is_ready(port):
            return
        if child.poll() is not None:
            raise RuntimeError("服务提前退出。请查看上方错误，并确认已解压全部文件且所在目录可写。")
        time.sleep(0.12)
    raise RuntimeError("启动超时。请确认本机允许访问 127.0.0.1，检查目录权限及端口占用。")


def reveal(port, show_browser):
    url = f"http://{LOOPBACK}:{port}/"
    print(f"LabelLens 已就绪   {url}", flush=True)
    if show_browser:
        try:
            if webbrowser.open(url):
                return
        except (webbrowser.Error, OSError):
            pass
        print("浏览器没有自动打开，请复制上方网址到浏览器。", flush=True)


def run(show_browser):
    port, reuse = choose_port(PORTS)
    if reuse:
        reveal(port, show_browser)
        return 0
    print(f"正在启动本地服务，端口 {port} ...", flush=True)
    cmd = [sys.executable, "-E", "-s", "-X", "utf8", str(ROOT / "app.py"),
           "--port", str(port), "--no-browser"]
    with subprocess.Popen(cmd, cwd=ROOT) as child:
        try:
            wait_ready(child, port)
            reveal(port, show_browser)
            print("使用时请保留本窗口。完成后按 Ctrl+C 停止本地服务。", flush=True)
            return child.wait()
        finally:
            if child.poll() is None:
                child.terminate()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Launch the local LabelLens desk")
    parser.add_argument("--no-browser", action="store_true", help="print URL only")
    try:
        sys.exit(run(not parser.parse_args().no_browser))
    except KeyboardInterrupt:
        print("已停止。")
    except (RuntimeError, OSError) as exc:
        print(f"LabelLens 启动失败。{exc}", file=sys.stderr)
        sys.exit(1)
