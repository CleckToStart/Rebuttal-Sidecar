"""Tests for in-app auto-updater logic, HTTP routes, and Simplified Chinese Inno Setup installer."""

from __future__ import annotations

import io
import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from config import APP_VERSION, AppConfig
from server import SidecarApp
from updater import UpdateManager, check_github_release, is_newer_version, parse_version

REPO_ROOT = Path(__file__).resolve().parent.parent


class _FakeResponse:
    def __init__(self, body: bytes, headers: dict | None = None, status: int = 200) -> None:
        self._buf = io.BytesIO(body)
        self.headers = headers or {}
        self.status = status

    def read(self, n: int = -1) -> bytes:
        return self._buf.read(n)

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *args) -> None:
        return None


def _http_json(url: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def test_version_parsing_and_comparison() -> None:
    assert parse_version("1.1.0") == (1, 1, 0)
    assert parse_version("v1.2.3-beta.1") == (1, 2, 3)
    assert parse_version("") == (0,)
    assert parse_version("invalid") == (0,)

    assert is_newer_version("1.2.0", "1.1.0") is True
    assert is_newer_version("v1.1.1", "1.1.0") is True
    assert is_newer_version("1.2", "1.1.9") is True
    assert is_newer_version("v1.1.0", "1.1.0") is False
    assert is_newer_version("1.0.9", "1.1.0") is False


def test_check_github_release_mocked() -> None:
    release_payload = {
        "tag_name": "v1.2.0",
        "name": "Rebuttal Sidecar v1.2.0",
        "body": "## Highlights\n- Chinese installer\n- Auto-update",
        "html_url": "https://github.com/CleckToStart/Rebuttal-Sidecar/releases/tag/v1.2.0",
        "published_at": "2026-12-03T10:00:00Z",
        "assets": [
            {
                "name": "RebuttalSidecar-Setup-1.2.0.exe",
                "browser_download_url": "https://example.invalid/RebuttalSidecar-Setup-1.2.0.exe",
                "size": 1024,
            }
        ],
    }

    payload_bytes = json.dumps(release_payload).encode("utf-8")
    with mock.patch(
        "updater.urllib.request.urlopen",
        side_effect=lambda *args, **kwargs: _FakeResponse(payload_bytes),
    ):
        newer = check_github_release(current_version="1.1.0")
        assert newer["ok"] is True
        assert newer["has_update"] is True
        assert newer["latest_version"] == "1.2.0"
        assert newer["asset_name"] == "RebuttalSidecar-Setup-1.2.0.exe"
        assert newer["download_url"] == "https://example.invalid/RebuttalSidecar-Setup-1.2.0.exe"

        same = check_github_release(current_version="1.2.0")
        assert same["ok"] is True
        assert same["has_update"] is False

    with mock.patch("updater.urllib.request.urlopen", side_effect=urllib.error.URLError("offline")):
        offline = check_github_release(current_version="1.1.0")
        assert offline["ok"] is False
        assert offline["has_update"] is False
        assert "无法连接更新服务器" in offline["error"]


def test_update_manager_download_pe_validation(tmp_path: Path) -> None:
    release_payload = {
        "tag_name": "v1.2.0",
        "name": "v1.2.0",
        "body": "Notes",
        "html_url": "https://github.com/CleckToStart/Rebuttal-Sidecar/releases/tag/v1.2.0",
        "assets": [
            {
                "name": "RebuttalSidecar-Setup-1.2.0.exe",
                "browser_download_url": "https://example.invalid/RebuttalSidecar-Setup-1.2.0.exe",
                "size": 8,
            }
        ],
    }
    mgr = UpdateManager(current_version="1.1.0", download_dir=tmp_path)

    payload_bytes = json.dumps(release_payload).encode("utf-8")
    with mock.patch(
        "updater.urllib.request.urlopen",
        side_effect=lambda *args, **kwargs: _FakeResponse(payload_bytes),
    ):
        st = mgr.check_now(async_run=False)
        assert st["state"] == "available"

    pe_bytes = b"MZ" + b"\x00" * 64
    with mock.patch(
        "updater.urllib.request.urlopen",
        return_value=_FakeResponse(pe_bytes, headers={"Content-Length": str(len(pe_bytes))}),
    ):
        mgr.start_download()
        for _ in range(40):
            cur = mgr.get_status()
            if cur["state"] in ("ready", "error"):
                break
            time.sleep(0.05)
        cur = mgr.get_status()
        assert cur["state"] == "ready"
        assert cur["progress_pct"] == 100
        assert Path(cur["installer_path"]).is_file()

    # Non-PE payload should be rejected cleanly
    bad_dir = tmp_path / "bad"
    mgr_bad = UpdateManager(current_version="1.1.0", download_dir=bad_dir)
    payload_bytes = json.dumps(release_payload).encode("utf-8")
    with mock.patch(
        "updater.urllib.request.urlopen",
        side_effect=lambda *args, **kwargs: _FakeResponse(payload_bytes),
    ):
        mgr_bad.check_now(async_run=False)
    with mock.patch(
        "updater.urllib.request.urlopen",
        return_value=_FakeResponse(b"<html>not an exe</html>", headers={"Content-Length": "23"}),
    ):
        mgr_bad.start_download()
        for _ in range(40):
            cur = mgr_bad.get_status()
            if cur["state"] in ("ready", "error"):
                break
            time.sleep(0.05)
        cur = mgr_bad.get_status()
        assert cur["state"] == "error"
        assert "校验失败" in cur["error"]


def test_updater_http_routes_and_config_persistence(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    feat_path = tmp_path / "features.json"
    feat_path.write_text(json.dumps({"paper": True, "patent": True}), encoding="utf-8")
    cfg = AppConfig(path=cfg_path, features_path=feat_path)
    app = SidecarApp(config=cfg, enable_watchers=False)
    port = app.start(port=0)
    url = f"http://127.0.0.1:{port}"
    try:
        code, settings = _http_json(f"{url}/api/settings")
        assert code == 200
        assert settings["app_version"] == APP_VERSION
        assert settings["auto_check_update"] is True
        assert settings["updater"]["state"] == "idle"

        code, upd_res = _http_json(
            f"{url}/api/settings/updater",
            method="PUT",
            body={"auto_check_update": False},
        )
        assert code == 200
        assert upd_res["auto_check_update"] is False

        cfg_reloaded = AppConfig(path=cfg_path, features_path=feat_path)
        assert cfg_reloaded.auto_check_update is False

        code, st = _http_json(f"{url}/api/updater/status")
        assert code == 200
        assert st["current_version"] == APP_VERSION
    finally:
        app.stop()


def test_chinese_installer_localization_and_upgrade_script() -> None:
    isl_path = REPO_ROOT / "installer" / "ChineseSimplified.isl"
    iss_path = REPO_ROOT / "installer" / "RebuttalSidecar.iss"

    assert isl_path.is_file()
    raw_isl_bytes = isl_path.read_bytes()
    assert raw_isl_bytes.startswith(b"\xef\xbb\xbf")  # UTF-8 with BOM for Inno Setup 6
    isl_text = raw_isl_bytes.decode("utf-8-sig")
    for required in (
        "LanguageName=简体中文",
        "LanguageID=$0804",
        "ButtonInstall=",
        "WelcomeLabel1=",
        "WizardSelectComponents=",
        "SetupAppRunningError=",
    ):
        assert required in isl_text

    iss_text = iss_path.read_text(encoding="utf-8-sig")
    assert "AppMutex=" not in iss_text
    for required in (
        'MessagesFile: "ChineseSimplified.isl"',
        "ShowLanguageDialog=no",
        "CloseApplications=force",
        "RestartApplications=yes",
        "GetInstalledVersion",
        "CompareVersionStrings",
        "PrepareToInstall",
        "ShouldAutoLaunchSilent",
    ):
        assert required in iss_text
