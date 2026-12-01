"""Tests for Windows ConPTY TerminalManager and protected /api/terminal/* routes."""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from config import AppConfig
from server import SidecarApp
from terminal_manager import TerminalManager


def test_conpty_session_executes_commands_and_resizes(tmp_path: Path) -> None:
    mgr = TerminalManager(
        env_provider=lambda: {
            "REBUTTAL_SIDECAR_MCP_URL": "http://127.0.0.1:18765/mcp",
            "REBUTTAL_SIDECAR_WORKSPACE": str(tmp_path),
        }
    )
    try:
        sess = mgr.create_session(cwd=str(tmp_path), shell="cmd", title="TestCMD")
        sid = sess["id"]
        session_obj = mgr.get_session(sid)
        _, sub_q, _, _ = session_obj.subscribe()

        mgr.write_input(sid, "echo RS_CONPTY_HELLO\r")
        mgr.write_input(sid, "echo %REBUTTAL_SIDECAR_MCP_URL%\r")
        resized = mgr.resize_session(sid, 120, 36)
        assert resized == {"id": sid, "cols": 120, "rows": 36}

        collected: list[str] = []
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            try:
                kind, data = sub_q.get(timeout=0.3)
                if kind == "data":
                    collected.append(data)
            except Exception:
                pass
            joined = "".join(collected)
            if "RS_CONPTY_HELLO" in joined and "http://127.0.0.1:18765/mcp" in joined:
                break

        joined = "".join(collected)
        assert "RS_CONPTY_HELLO" in joined
        assert "http://127.0.0.1:18765/mcp" in joined
    finally:
        t0 = time.monotonic()
        mgr.close_all()
        assert (time.monotonic() - t0) < 3.0


def test_terminal_http_routes_security_and_sse_stream(tmp_path: Path) -> None:
    cfg = AppConfig(tmp_path / "term_cfg.json")
    app = SidecarApp(config=cfg)
    port = app.start(port=0)
    base = f"http://127.0.0.1:{port}"

    try:
        # Foreign Origin blocked
        req_evil = urllib.request.Request(f"{base}/api/terminal/info", headers={"Origin": "https://evil.example"})
        with pytest.raises(urllib.error.HTTPError) as exc_origin:
            urllib.request.urlopen(req_evil, timeout=3)
        assert exc_origin.value.code == 403

        info = json.loads(urllib.request.urlopen(f"{base}/api/terminal/info", timeout=3).read().decode("utf-8"))
        token = info["token"]
        assert token

        # Missing token blocked on mutation routes
        req_unauth = urllib.request.Request(
            f"{base}/api/terminal/sessions",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_tok:
            urllib.request.urlopen(req_unauth, timeout=3)
        assert exc_tok.value.code == 403

        # Authorized session creation + SSE stream + input + resize + delete
        req_create = urllib.request.Request(
            f"{base}/api/terminal/sessions",
            data=json.dumps({"cwd": str(tmp_path), "shell": "cmd"}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Sidecar-Term-Token": token},
            method="POST",
        )
        created = json.loads(urllib.request.urlopen(req_create, timeout=5).read().decode("utf-8"))
        sid = created["session"]["id"]

        received: list[str] = []
        ready = threading.Event()
        stop_ev = threading.Event()

        def read_sse() -> None:
            with urllib.request.urlopen(f"{base}/api/terminal/sessions/{sid}/stream?token={token}", timeout=8) as resp:
                ready.set()
                while not stop_ev.is_set():
                    line = resp.readline().decode("utf-8", errors="replace")
                    if not line:
                        break
                    if line.startswith("data:"):
                        try:
                            payload = json.loads(line[5:].strip())
                            if payload.get("d"):
                                received.append(payload["d"])
                                if "TERM_SSE_OK_88" in "".join(received):
                                    break
                        except json.JSONDecodeError:
                            pass

        t = threading.Thread(target=read_sse, daemon=True)
        t.start()
        assert ready.wait(timeout=3)

        req_in = urllib.request.Request(
            f"{base}/api/terminal/sessions/{sid}/input",
            data=json.dumps({"data": "echo TERM_SSE_OK_88\r"}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Sidecar-Term-Token": token},
            method="POST",
        )
        assert urllib.request.urlopen(req_in, timeout=3).status == 200

        t.join(timeout=8)
        stop_ev.set()
        assert "TERM_SSE_OK_88" in "".join(received)

        req_del = urllib.request.Request(
            f"{base}/api/terminal/sessions/{sid}",
            headers={"X-Sidecar-Term-Token": token},
            method="DELETE",
        )
        assert urllib.request.urlopen(req_del, timeout=3).status == 200
    finally:
        app.stop()
