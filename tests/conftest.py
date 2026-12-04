# -*- coding: utf-8 -*-
"""MT-COL-06 / gemfacet-15 测试公共夹具。

- 把 backend 加入 sys.path；
- 每个测试用独立临时 SQLite（直接改 db 模块全局，规避 GEMFACET_DATA 导入期固化）；
- gf_server：以子进程方式启动真实 CherryPy 服务（含 seed），供 HTTP/并发用例使用。
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

WORKSPACE = Path(__file__).resolve().parents[1]
BACKEND = WORKSPACE / "backend"
FRONTEND = WORKSPACE / "frontend"

if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


@pytest.fixture(autouse=True)
def isolated_gf_db(tmp_path, monkeypatch):
    """每个测试独立数据库；服务层与同进程代码都经 db.connect() 读取此全局。"""
    import db

    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "gemfacet.sqlite3")
    yield


def _free_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.close()
    return port


class GfHttp:
    """极简 JSON HTTP 客户端，携带登录会话 Cookie。"""

    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.cookie: str | None = None

    def login(self, username: str = "dispatcher", password: str = "gemfacet") -> dict:
        status, body = self.call(
            "POST", "/api/login", {"username": username, "password": password}, with_cookie=False
        )
        assert status == 200, body
        return body

    def call(self, method: str, path: str, body=None, *, with_cookie: bool = True):
        url = self.base + path
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json; charset=utf-8"}
        if with_cookie and self.cookie:
            headers["Cookie"] = self.cookie
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8")
                if not self.cookie:
                    set_cookie = resp.headers.get("Set-Cookie") or ""
                    if set_cookie:
                        self.cookie = set_cookie.split(";", 1)[0]
                return resp.status, json.loads(raw or "{}")
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", "replace")
            try:
                return exc.code, json.loads(raw or "{}")
            except json.JSONDecodeError:
                return exc.code, {"detail": raw}


@pytest.fixture
def gf_server(tmp_path):
    """启动真实后端子进程；数据库指向本测试 tmp_path，与服务层夹具同库。"""
    if __import__("importlib.util").util.find_spec("cherrypy") is None:
        pytest.skip("当前解释器未安装 cherrypy，跳过 HTTP 端到端用例")

    port = _free_port()
    env = os.environ.copy()
    env.update(
        {
            "GEMFACET_DATA": str(tmp_path),
            "GEMFACET_PORT": str(port),
            "PYTHONPATH": str(BACKEND),
            "GEMFACET_FRONTEND": str(FRONTEND),
            "GEMFACET_SECRET": "gf15-test-secret",
        }
    )
    proc = subprocess.Popen(
        [sys.executable, str(BACKEND / "main.py")],
        cwd=str(BACKEND),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.time() + 30
        last_out = ""
        while time.time() < deadline:
            if proc.poll() is not None:
                last_out = proc.stdout.read() if proc.stdout else ""
                raise RuntimeError(f"gemfacet 服务提前退出:\n{last_out[-3000:]}")
            try:
                urllib.request.urlopen(base + "/login", timeout=2).read()
                break
            except Exception:  # noqa: BLE001 - 启动中
                time.sleep(0.25)
        else:
            raise RuntimeError("gemfacet 服务 30s 内未就绪")

        http = GfHttp(base)
        http.login()
        yield http
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=8)
