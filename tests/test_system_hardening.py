"""Regression and smoke tests for process Job Objects, watcher throttling, MCP isolation, idle hibernation, and UTC reminder scheduling."""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from config import AppConfig, get_windows_autostart_enabled, set_windows_autostart
from patent_timeline import (
    APP_USER_MODEL_ID,
    PowerAwareReminderScheduler,
    compute_next_reminder_utc,
)
from proc_utils import _get_global_job_handle, run_cmd
from server import SidecarApp
from watcher import _fast_should_drop_manuscript, _fast_should_drop_patent


def test_job_object_and_safe_run_cmd() -> None:
    if os.name == "nt":
        job = _get_global_job_handle()
        assert job is not None and job > 0
    res = run_cmd([sys.executable, "-c", "print('job_ok' * 1500)"], timeout=10)
    assert res.returncode == 0
    assert "job_ok" in res.stdout


def test_watcher_fast_extension_and_ignored_dir_filter() -> None:
    assert _fast_should_drop_manuscript(r"E:\repo\paper\main.aux") is True
    assert _fast_should_drop_manuscript(r"E:\repo\paper\main.log") is True
    assert _fast_should_drop_manuscript(r"E:\repo\paper\main.synctex.gz") is True
    assert _fast_should_drop_manuscript(r"E:\repo\paper\notes.tmp") is True
    assert _fast_should_drop_manuscript(r"E:\repo\.git\objects\aa\bb.tex") is True
    assert _fast_should_drop_manuscript(r"E:\repo\paper\main.tex") is False
    assert _fast_should_drop_manuscript(r"E:\repo\paper\.rebuttal_todo.json") is False

    assert _fast_should_drop_patent(r"E:\pat\~$disclosure.docx") is True
    assert _fast_should_drop_patent(r"E:\pat\temp.tmp") is True
    assert _fast_should_drop_patent(r"E:\pat\.git\HEAD") is True
    assert _fast_should_drop_patent(r"E:\pat\disclosure.md") is False
    assert _fast_should_drop_patent(r"E:\pat\.patent_meta.json") is False


def test_mcp_watcher_isolation_idle_hibernation_and_window_focus(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))

    ws_root = tmp_path / "ws"
    mdir = ws_root / "docs" / "manuscripts" / "m1"
    mdir.mkdir(parents=True)
    (mdir / "main.tex").write_text("\\documentclass{article}\n\\begin{document}Hi\\end{document}\n", encoding="utf-8")

    # MCP standalone mode disables duplicate file observers
    mcp_cfg = AppConfig(tmp_path / "cfg_mcp.json")
    mcp_app = SidecarApp(config=mcp_cfg, initial_workspace=str(ws_root), enable_watchers=False)
    try:
        assert mcp_app.watcher._observer is None
        assert mcp_app.patent_watcher._observer is None
    finally:
        mcp_app.stop()

    # Main server lifecycle visibility, idle hibernation, and focus hook
    cfg = AppConfig(tmp_path / "cfg_main.json")
    app = SidecarApp(config=cfg, initial_workspace=str(ws_root), enable_watchers=True)
    focus_calls: list[bool] = []
    app.focus_window_fn = lambda: focus_calls.append(True)
    port = app.start(port=0)
    base = f"http://127.0.0.1:{port}"

    def _req(method: str, path: str, body: dict | None = None) -> dict:
        data = None if body is None else json.dumps(body).encode("utf-8")
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(f"{base}{path}", data=data, headers=headers, method=method)
        return json.loads(urllib.request.urlopen(req, timeout=5).read().decode("utf-8"))

    try:
        st0 = _req("GET", "/api/lifecycle/status")
        assert st0["hibernated"] is False
        assert st0["watchers_enabled"] is True

        vis_off = _req("POST", "/api/lifecycle/visibility", {"visible": False})
        assert vis_off["visible"] is False

        hib = app.enter_idle_hibernation()
        assert hib["hibernated"] is True
        st1 = _req("GET", "/api/lifecycle/status")
        assert st1["hibernated"] is True

        vis_on = _req("POST", "/api/lifecycle/visibility", {"visible": True})
        assert vis_on["hibernated"] is False
        assert vis_on["visible"] is True

        foc = _req("POST", "/api/window/focus", {})
        assert foc["focused"] is True
        assert focus_calls == [True]
    finally:
        app.stop()


def test_power_aware_scheduler_utc_recalibration_and_dedup(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr("patent_timeline.send_windows_toast", lambda title, body, icon_path=None: True)

    cfg = AppConfig(tmp_path / "cfg_sched.json")
    cfg.update_reminders({"daily_time": "09:30", "advance_days": 30})
    patent_dir = tmp_path / "p1"
    patent_dir.mkdir(parents=True)
    (patent_dir / ".patent_meta.json").write_text(
        json.dumps(
            {
                "title": "Wake Test Patent",
                "patent_type": "invention",
                "stage": "filing",
                "custom_deadlines": [{"id": "d1", "title": "OA回复", "due_date": "2026-12-03", "done": False}],
            }
        ),
        encoding="utf-8",
    )
    cfg.record_patent(str(patent_dir), name="Wake Test Patent")

    assert APP_USER_MODEL_ID == "CleckToStart.RebuttalSidecar.Desktop"

    next_utc = compute_next_reminder_utc(cfg)
    assert next_utc.tzinfo == timezone.utc

    fired: list[dict] = []
    scheduler = PowerAwareReminderScheduler(cfg, on_alerts_fired=lambda s: fired.append(s))
    # Force an overdue next_target_utc to simulate waking from laptop sleep
    scheduler.next_target_utc = datetime.now(timezone.utc) - timedelta(hours=2)
    res1 = scheduler.recalibrate(reason="power_resume")
    assert res1["notified"] >= 1
    assert len(fired) == 1

    # Immediate second wake broadcast on the same day must NOT fire duplicate alerts
    scheduler.next_target_utc = datetime.now(timezone.utc) - timedelta(minutes=5)
    res2 = scheduler.recalibrate(reason="time_change")
    assert res2["notified"] == 0
    assert len(fired) == 1
    assert scheduler.next_target_utc > datetime.now(timezone.utc)


def test_close_action_preference_persistence_and_api(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    cfg_path = tmp_path / "cfg_close.json"
    cfg = AppConfig(cfg_path)
    app = SidecarApp(config=cfg, enable_watchers=False)
    port = app.start(port=0)
    base = f"http://127.0.0.1:{port}"

    def _req(method: str, path: str, body: dict | None = None) -> dict:
        data = None if body is None else json.dumps(body).encode("utf-8")
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(f"{base}{path}", data=data, headers=headers, method=method)
        return json.loads(urllib.request.urlopen(req, timeout=5).read().decode("utf-8"))

    try:
        st0 = _req("GET", "/api/settings")
        assert st0["close_action"] == "ask"

        r1 = _req("PUT", "/api/settings/close-action", {"close_action": "minimize"})
        assert r1["close_action"] == "minimize"
        assert AppConfig(cfg_path).close_action == "minimize"

        r2 = _req("PUT", "/api/settings/close-action", {"close_action": "exit"})
        assert r2["close_action"] == "exit"

        r_bad = _req("PUT", "/api/settings/close-action", {"close_action": "invalid_val"})
        assert r_bad["close_action"] == "ask"
    finally:
        app.stop()


def test_no_hidden_powershell_or_implicit_boot_restart() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    patent_timeline_src = (repo_root / "src" / "patent_timeline.py").read_text(encoding="utf-8")
    main_src = (repo_root / "src" / "main.py").read_text(encoding="utf-8")

    assert "powershell.exe" not in patent_timeline_src.lower()
    assert "-windowstyle" not in patent_timeline_src.lower()
    assert "RegisterApplicationRestart" not in main_src


def test_windows_autostart_registry_and_api(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))

    if os.name == "nt":
        import winreg

        test_subkey = r"Software\RebuttalSidecar_TestRun"
        try:
            assert get_windows_autostart_enabled(subkey=test_subkey, value_name="TestVal") is False
            res_on = set_windows_autostart(True, command='"C:\\Test\\App.exe"', subkey=test_subkey, value_name="TestVal")
            assert res_on["enabled"] is True
            assert res_on["supported"] is True
            assert get_windows_autostart_enabled(subkey=test_subkey, value_name="TestVal") is True

            res_off = set_windows_autostart(False, subkey=test_subkey, value_name="TestVal")
            assert res_off["enabled"] is False
            assert get_windows_autostart_enabled(subkey=test_subkey, value_name="TestVal") is False
        finally:
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, test_subkey)
            except OSError:
                pass

    fake_state = {"enabled": False}
    monkeypatch.setattr("server.get_windows_autostart_enabled", lambda: fake_state["enabled"])

    def _fake_set_autostart(enabled: bool) -> dict:
        fake_state["enabled"] = bool(enabled)
        return {
            "enabled": fake_state["enabled"],
            "supported": True,
            "command": '"C:\\Test\\RebuttalSidecar.exe"' if fake_state["enabled"] else "",
            "message": "已开启开机自动启动" if fake_state["enabled"] else "已关闭开机自动启动",
        }

    monkeypatch.setattr("server.set_windows_autostart", _fake_set_autostart)

    cfg_path = tmp_path / "cfg_autostart.json"
    cfg = AppConfig(cfg_path)
    app = SidecarApp(config=cfg, enable_watchers=False)
    port = app.start(port=0)
    base = f"http://127.0.0.1:{port}"

    def _req(method: str, path: str, body: dict | None = None, origin: str | None = None) -> tuple[int, dict]:
        data = None if body is None else json.dumps(body).encode("utf-8")
        headers = {"Content-Type": "application/json"} if data is not None else {}
        if origin is not None:
            headers["Origin"] = origin
        req = urllib.request.Request(f"{base}{path}", data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    try:
        code0, st0 = _req("GET", "/api/settings")
        assert code0 == 200
        assert st0["auto_start"] is False

        code_on, r_on = _req("PUT", "/api/settings/autostart", {"auto_start": True})
        assert code_on == 200
        assert r_on["auto_start"] is True
        assert AppConfig(cfg_path).auto_start is True

        code_off, r_off = _req("PUT", "/api/settings/autostart", {"auto_start": False})
        assert code_off == 200
        assert r_off["auto_start"] is False
        assert AppConfig(cfg_path).auto_start is False

        code_bad, _ = _req("PUT", "/api/settings/autostart", {"auto_start": True}, origin="https://evil.example")
        assert code_bad == 403
    finally:
        app.stop()


def test_window_focus_rejects_different_desktop_and_missing_window(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    cfg = AppConfig(tmp_path / "cfg_focus.json")
    app = SidecarApp(config=cfg, enable_watchers=False)
    app.desktop_name = "exebox-hidden"
    exits: list[bool] = []
    app.request_exit_fn = lambda: exits.append(True)
    app.focus_window_fn = lambda: True
    port = app.start(port=0)
    base = f"http://127.0.0.1:{port}"

    def _post_focus(desktop: str) -> tuple[int, dict]:
        data = json.dumps({"desktop": desktop}).encode("utf-8")
        req = urllib.request.Request(
            f"{base}/api/window/focus",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    try:
        code_diff, body_diff = _post_focus("Default")
        assert code_diff == 409
        assert body_diff["focused"] is False
        assert body_diff["reason"] == "different_desktop"
        time.sleep(0.25)
        assert exits == [True]

        app.desktop_name = "Default"
        app.focus_window_fn = lambda: False
        code_nowin, body_nowin = _post_focus("Default")
        assert code_nowin == 409
        assert body_nowin["focused"] is False
        assert body_nowin["reason"] == "no_window"

        app.focus_window_fn = lambda: True
        code_ok, body_ok = _post_focus("Default")
        assert code_ok == 200
        assert body_ok["focused"] is True
    finally:
        app.stop()


def test_win32_power_monitor_starts_and_stops_cleanly() -> None:
    if os.name != "nt":
        return
    from main import Win32PowerMonitor, _get_win32_desktop_name

    assert isinstance(_get_win32_desktop_name(), str)
    mon = Win32PowerMonitor(on_event=lambda _r: None)
    mon.start()
    try:
        assert mon._thread is not None and mon._thread.is_alive()
    finally:
        mon.stop()
    assert mon._thread is None

