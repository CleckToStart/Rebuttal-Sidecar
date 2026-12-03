"""In-app GitHub Releases version checker, downloader, and detached installer launcher."""

from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from config import APP_VERSION, GITHUB_REPO

_DETACHED_PROCESS = 0x00000008
_CREATE_NEW_PROCESS_GROUP = 0x00000200
_CREATE_BREAKAWAY_FROM_JOB = 0x01000000


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_version(raw: str) -> tuple[int, ...]:
    """Parse a semantic version string such as 'v1.2.3-beta' into an integer tuple."""
    text = str(raw or "").strip()
    if not text:
        return (0,)
    if text[0] in ("v", "V"):
        text = text[1:].strip()
    core = re.split(r"[-+\s]", text, maxsplit=1)[0]
    nums = re.findall(r"\d+", core)
    if not nums:
        return (0,)
    return tuple(int(part) for part in nums)


def is_newer_version(latest: str, current: str) -> bool:
    """Return True when latest is strictly newer than current."""
    a = parse_version(latest)
    b = parse_version(current)
    width = max(len(a), len(b))
    a_pad = a + (0,) * (width - len(a))
    b_pad = b + (0,) * (width - len(b))
    return a_pad > b_pad


def _pick_installer_asset(assets: list) -> dict | None:
    """Pick RebuttalSidecar-Setup-*.exe first, otherwise the first .exe release asset."""
    exe_assets = [
        item
        for item in (assets or [])
        if isinstance(item, dict)
        and str(item.get("name", "")).lower().endswith(".exe")
        and str(item.get("browser_download_url", "")).strip()
    ]
    if not exe_assets:
        return None
    for item in exe_assets:
        name = str(item.get("name", "")).lower()
        if "rebuttalsidecar-setup" in name or "setup" in name:
            return item
    return exe_assets[0]


def check_github_release(
    repo: str = GITHUB_REPO,
    current_version: str = APP_VERSION,
    timeout: float = 6.0,
) -> dict:
    """Query GitHub latest release metadata without raising unhandled network exceptions."""
    checked_at = _utc_now_iso()
    base_result = {
        "ok": False,
        "current_version": str(current_version),
        "latest_version": "",
        "has_update": False,
        "release_name": "",
        "release_notes": "",
        "release_url": f"https://github.com/{repo}/releases",
        "published_at": "",
        "asset_name": "",
        "download_url": "",
        "asset_size": 0,
        "checked_at": checked_at,
        "error": "",
    }
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"RebuttalSidecar/{current_version}",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_text = resp.read().decode("utf-8", errors="replace")
        payload = json.loads(raw_text)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {**base_result, "error": "仓库尚未发布 GitHub Release 发行版"}
        if exc.code == 403:
            return {**base_result, "error": "GitHub API 访问频率受限，请稍后再试或直接前往 Release 页面"}
        return {**base_result, "error": f"检查更新失败 (HTTP {exc.code})"}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return {**base_result, "error": f"无法连接更新服务器: {exc}"}

    if not isinstance(payload, dict):
        return {**base_result, "error": "更新服务器返回格式无效"}

    tag_name = str(payload.get("tag_name") or "").strip()
    latest_clean = tag_name.lstrip("vV").strip() or tag_name
    asset = _pick_installer_asset(payload.get("assets") or [])
    has_update = bool(latest_clean and is_newer_version(latest_clean, current_version))

    return {
        "ok": True,
        "current_version": str(current_version),
        "latest_version": latest_clean,
        "has_update": has_update,
        "release_name": str(payload.get("name") or tag_name or ""),
        "release_notes": str(payload.get("body") or "").strip(),
        "release_url": str(payload.get("html_url") or base_result["release_url"]),
        "published_at": str(payload.get("published_at") or ""),
        "asset_name": str(asset.get("name") or "") if asset else "",
        "download_url": str(asset.get("browser_download_url") or "") if asset else "",
        "asset_size": int(asset.get("size") or 0) if asset else 0,
        "checked_at": checked_at,
        "error": "",
    }


def _verify_pe_executable(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        if path.stat().st_size < 2:
            return False
        with path.open("rb") as fp:
            return fp.read(2) == b"MZ"
    except OSError:
        return False


def _detect_install_scope_flag() -> str:
    """Return '/ALLUSERS' when installed system-wide only, else '/CURRENTUSER'."""
    if os.name != "nt":
        return "/CURRENTUSER"
    try:
        import winreg

        subkey = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{B4A1E7F9-9C3A-4F6D-8F14-7B8A5C2E1D09}_is1"
        has_hkcu = False
        has_hklm = False
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey):
                has_hkcu = True
        except OSError:
            pass
        if not has_hkcu:
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, subkey):
                    has_hklm = True
            except OSError:
                pass
        if has_hklm and not has_hkcu:
            return "/ALLUSERS"
    except Exception:
        pass
    return "/CURRENTUSER"


def launch_detached_installer(installer_path: Path, silent: bool = True) -> None:
    """Launch setup .exe completely detached from the parent Windows Job Object."""
    resolved = Path(installer_path).resolve()
    if not _verify_pe_executable(resolved):
        raise ValueError(f"安装包文件无效或不存在: {resolved}")

    scope_flag = _detect_install_scope_flag()
    if silent:
        args_list = ["/SILENT", scope_flag, "/CLOSEAPPLICATIONS", "/SP-", "/LAUNCHAFTER=1"]
        args_str = " ".join(args_list)
    else:
        args_list = ["/CLOSEAPPLICATIONS", "/SP-"]
        args_str = " ".join(args_list)

    if os.name == "nt":
        # ShellExecuteW opens through the shell so it does not inherit JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE.
        rc = int(
            ctypes.windll.shell32.ShellExecuteW(
                None,
                "open",
                str(resolved),
                args_str,
                str(resolved.parent),
                1,
            )
        )
        if rc > 32:
            return
        flags = _CREATE_BREAKAWAY_FROM_JOB | _DETACHED_PROCESS | _CREATE_NEW_PROCESS_GROUP
        try:
            subprocess.Popen(
                [str(resolved), *args_list],
                cwd=str(resolved.parent),
                creationflags=flags,
                close_fds=True,
            )
            return
        except OSError:
            subprocess.Popen(
                [str(resolved), *args_list],
                cwd=str(resolved.parent),
                creationflags=_DETACHED_PROCESS | _CREATE_NEW_PROCESS_GROUP,
                close_fds=True,
            )
            return

    subprocess.Popen([str(resolved), *args_list], cwd=str(resolved.parent), start_new_session=True, close_fds=True)


class UpdateManager:
    """Thread-safe coordinator for checking, downloading, and installing updates."""

    def __init__(
        self,
        repo: str = GITHUB_REPO,
        current_version: str = APP_VERSION,
        on_event: Callable[[dict], None] | None = None,
        download_dir: Path | None = None,
    ) -> None:
        self.repo = repo
        self.current_version = str(current_version)
        self.on_event = on_event
        self.download_dir = Path(download_dir) if download_dir else (Path(tempfile.gettempdir()) / "RebuttalSidecar" / "updates")
        self._lock = threading.Lock()
        self._download_thread: threading.Thread | None = None
        self._state: dict = {
            "state": "idle",
            "current_version": self.current_version,
            "latest_version": "",
            "has_update": False,
            "release_name": "",
            "release_notes": "",
            "release_url": f"https://github.com/{self.repo}/releases",
            "published_at": "",
            "asset_name": "",
            "download_url": "",
            "asset_size": 0,
            "downloaded_bytes": 0,
            "progress_pct": 0,
            "installer_path": "",
            "checked_at": "",
            "message": "",
            "error": "",
        }

    def _emit(self, snapshot: dict) -> None:
        if self.on_event:
            try:
                self.on_event(snapshot)
            except Exception:
                pass

    def get_status(self) -> dict:
        with self._lock:
            return dict(self._state)

    def _update_state(self, emit: bool = True, **patch) -> dict:
        with self._lock:
            self._state.update(patch)
            snap = dict(self._state)
        if emit:
            self._emit(snap)
        return snap

    def check_now(self, async_run: bool = False) -> dict:
        if async_run:
            snap = self._update_state(state="checking", error="", message="正在检查新版本...")
            threading.Thread(target=self._run_check_sync, name="updater-check", daemon=True).start()
            return snap
        return self._run_check_sync()

    def _run_check_sync(self) -> dict:
        self._update_state(state="checking", error="", message="正在检查新版本...")
        info = check_github_release(repo=self.repo, current_version=self.current_version)
        if not info["ok"]:
            return self._update_state(
                state="error",
                checked_at=info["checked_at"],
                release_url=info["release_url"],
                error=info["error"],
                message=info["error"],
            )

        has_update = bool(info["has_update"])
        next_state = "available" if has_update else "up_to_date"
        msg = (
            f"发现新版本 v{info['latest_version']}"
            if has_update
            else f"当前已是最新版本 v{self.current_version}"
        )
        with self._lock:
            existing_installer = Path(self._state.get("installer_path") or "")
            same_asset_ready = (
                has_update
                and info["asset_name"]
                and existing_installer.name == info["asset_name"]
                and _verify_pe_executable(existing_installer)
            )
            if same_asset_ready:
                next_state = "ready"
                msg = f"安装包 v{info['latest_version']} 已就绪，可立即覆盖安装"

        return self._update_state(
            state=next_state,
            latest_version=info["latest_version"],
            has_update=has_update,
            release_name=info["release_name"],
            release_notes=info["release_notes"],
            release_url=info["release_url"],
            published_at=info["published_at"],
            asset_name=info["asset_name"],
            download_url=info["download_url"],
            asset_size=info["asset_size"],
            checked_at=info["checked_at"],
            error="",
            message=msg,
        )

    def start_download(self) -> dict:
        with self._lock:
            if self._state["state"] == "downloading":
                return dict(self._state)
            download_url = str(self._state.get("download_url") or "").strip()
            asset_name = Path(str(self._state.get("asset_name") or "RebuttalSidecar-Setup.exe")).name
            asset_size = int(self._state.get("asset_size") or 0)
            if not download_url:
                raise ValueError("当前版本没有可用的 Windows 安装包下载链接，请前往 Release 页面下载。")

            self.download_dir.mkdir(parents=True, exist_ok=True)
            target_path = self.download_dir / asset_name
            if _verify_pe_executable(target_path) and (asset_size <= 0 or target_path.stat().st_size == asset_size):
                self._state.update(
                    state="ready",
                    downloaded_bytes=target_path.stat().st_size,
                    progress_pct=100,
                    installer_path=str(target_path),
                    error="",
                    message="安装包已下载就绪，点击即可退出并覆盖更新",
                )
                snap = dict(self._state)
                emit_now = True
            else:
                emit_now = False
                self._state.update(
                    state="downloading",
                    downloaded_bytes=0,
                    progress_pct=0,
                    installer_path="",
                    error="",
                    message=f"正在下载 {asset_name}...",
                )
                snap = dict(self._state)

        if emit_now:
            self._emit(snap)
            return snap

        self._emit(snap)
        self._download_thread = threading.Thread(
            target=self._download_worker,
            args=(download_url, target_path, asset_size),
            name="updater-download",
            daemon=True,
        )
        self._download_thread.start()
        return snap

    def _download_worker(self, download_url: str, target_path: Path, expected_size: int) -> None:
        part_path = target_path.with_suffix(target_path.suffix + ".part")
        try:
            req = urllib.request.Request(
                download_url,
                headers={"User-Agent": f"RebuttalSidecar/{self.current_version}"},
                method="GET",
            )
            downloaded = 0
            last_emit_ts = 0.0
            with urllib.request.urlopen(req, timeout=30.0) as resp:
                header_len = resp.headers.get("Content-Length")
                total_bytes = int(header_len) if header_len and header_len.isdigit() else expected_size
                with part_path.open("wb") as out_fp:
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        out_fp.write(chunk)
                        downloaded += len(chunk)
                        now = time.monotonic()
                        if now - last_emit_ts >= 0.25:
                            pct = int(min(99, round(downloaded * 100 / total_bytes))) if total_bytes > 0 else 0
                            self._update_state(
                                state="downloading",
                                asset_size=total_bytes,
                                downloaded_bytes=downloaded,
                                progress_pct=pct,
                                message=f"正在下载更新 ({pct}%)" if total_bytes > 0 else f"已下载 {downloaded // 1024} KB",
                            )
                            last_emit_ts = now

            if not _verify_pe_executable(part_path):
                part_path.unlink(missing_ok=True)
                self._update_state(
                    state="error",
                    error="下载的安装包校验失败（非有效 Windows 可执行文件）",
                    message="下载的安装包校验失败",
                )
                return

            os.replace(part_path, target_path)
            final_size = target_path.stat().st_size
            self._update_state(
                state="ready",
                asset_size=final_size,
                downloaded_bytes=final_size,
                progress_pct=100,
                installer_path=str(target_path),
                error="",
                message="安装包下载完成，点击立即覆盖安装",
            )
        except Exception as exc:
            part_path.unlink(missing_ok=True)
            self._update_state(
                state="error",
                error=f"下载更新失败: {exc}",
                message=f"下载更新失败: {exc}",
            )

    def install_downloaded(
        self,
        silent: bool = True,
        on_before_exit: Callable[[], None] | None = None,
    ) -> dict:
        with self._lock:
            installer_str = str(self._state.get("installer_path") or "").strip()
        if not installer_str:
            raise ValueError("尚未下载安装包，请先下载更新。")
        installer_path = Path(installer_str)
        if not _verify_pe_executable(installer_path):
            raise ValueError(f"安装包损坏或已被移除: {installer_path}")

        launch_detached_installer(installer_path, silent=silent)
        snap = self._update_state(
            state="installing",
            error="",
            message="已启动安装程序，Rebuttal Sidecar 即将退出并完成覆盖更新...",
        )
        if on_before_exit:
            threading.Timer(0.4, on_before_exit).start()
        return snap
