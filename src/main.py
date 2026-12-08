"""Desktop entrypoint for Rebuttal Sidecar (Frameless PyWebView + local ThreadingWSGIServer)."""

from __future__ import annotations

import argparse
import ctypes
import faulthandler
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from ctypes import wintypes
from pathlib import Path
from typing import Callable

from config import AppConfig
from mcp_server import default_runtime_path, run_stdio_mcp_server
from patent_timeline import APP_USER_MODEL_ID, PowerAwareReminderScheduler, run_reminder_check
from server import SidecarApp

_CRASH_LOG_FP = None
_SINGLE_INSTANCE_MUTEX: int | None = None

WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_QUIT = 0x0012
WM_TIMECHANGE = 0x001E
WM_POWERBROADCAST = 0x0218
PBT_APMRESUMESUSPEND = 0x0007
PBT_APMRESUMEAUTOMATIC = 0x0012
ERROR_ALREADY_EXISTS = 183


def _enable_crash_capture() -> None:
    """Capture fatal C-extension/Win32 segfault tracebacks into a persistent local crash log."""
    global _CRASH_LOG_FP
    try:
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
        log_dir = base / "RebuttalSidecar"
        log_dir.mkdir(parents=True, exist_ok=True)
        crash_path = log_dir / "crash.log"
        _CRASH_LOG_FP = open(crash_path, "a", encoding="utf-8", errors="replace")
        faulthandler.enable(file=_CRASH_LOG_FP, all_threads=True)
    except Exception:
        pass


def _register_win_restart_and_appid() -> None:
    """Bind Windows AppUserModelID for native notifications without implicit boot auto-restart."""
    if os.name != "nt":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:
        pass


def _get_win32_desktop_name() -> str:
    """Return the active Win32 desktop name for the current thread (e.g. 'Default')."""
    if os.name != "nt":
        return ""
    try:
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetCurrentThreadId.argtypes = []
        k32.GetCurrentThreadId.restype = wintypes.DWORD
        u32.GetThreadDesktop.argtypes = [wintypes.DWORD]
        u32.GetThreadDesktop.restype = wintypes.HANDLE
        u32.GetUserObjectInformationW.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        ]
        u32.GetUserObjectInformationW.restype = wintypes.BOOL

        hdesk = u32.GetThreadDesktop(k32.GetCurrentThreadId())
        if not hdesk:
            return ""
        buf = ctypes.create_unicode_buffer(256)
        needed = wintypes.DWORD(0)
        ok = u32.GetUserObjectInformationW(hdesk, 2, buf, ctypes.sizeof(buf), ctypes.byref(needed))
        return str(buf.value or "").strip() if ok else ""
    except Exception:
        return ""


def _focus_running_instance(workspace_arg: str = "") -> bool:
    """Ask an already-running desktop Sidecar instance to foreground its window."""
    rt_path = default_runtime_path()
    if not rt_path.is_file():
        return False
    try:
        info = json.loads(rt_path.read_text(encoding="utf-8"))
        http_url = str(info.get("http_url", "")).strip()
        if not http_url:
            return False
        req = urllib.request.Request(
            f"{http_url}/api/window/focus",
            data=json.dumps(
                {"workspace": workspace_arg, "desktop": _get_win32_desktop_name()},
                ensure_ascii=False,
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            if not (200 <= resp.status < 300):
                return False
            payload = json.loads(resp.read().decode("utf-8"))
            return bool(payload.get("focused", False))
    except urllib.error.HTTPError as exc:
        if exc.code == 409:
            # Running instance lives on a different Win32 desktop or has no window; give it time to exit cleanly.
            time.sleep(0.8)
        return False
    except (OSError, urllib.error.URLError, ValueError):
        return False


def _acquire_single_instance_mutex(workspace_arg: str = "") -> bool:
    """Return True if this process owns the singleton mutex; False if handed off to running instance."""
    global _SINGLE_INSTANCE_MUTEX
    if os.name != "nt":
        return True
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        k32.CreateMutexW.restype = wintypes.HANDLE
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.restype = wintypes.BOOL
        handle = k32.CreateMutexW(None, False, "Local\\RebuttalSidecar_SingleInstance_v1")
        if not handle:
            return True
        if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
            if _focus_running_instance(workspace_arg):
                k32.CloseHandle(handle)
                return False
        _SINGLE_INSTANCE_MUTEX = int(handle)
    except Exception:
        pass
    return True


class Win32PowerMonitor:
    """Hidden Win32 message-only window listening for system resume and clock-change broadcasts."""

    def __init__(self, on_event: Callable[[str], None]) -> None:
        self._on_event = on_event
        self._thread: threading.Thread | None = None
        self._thread_id: int = 0
        self._hwnd: int = 0
        self._ready = threading.Event()
        self._stop_requested = False
        self._wndproc_ref = None

    def start(self) -> None:
        if os.name != "nt" or (self._thread is not None and self._thread.is_alive()):
            return
        self._stop_requested = False
        self._ready.clear()
        self._thread = threading.Thread(target=self._run_message_loop, name="win32-power-monitor", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=1.5)

    def stop(self) -> None:
        self._stop_requested = True
        if os.name != "nt" or not self._thread_id:
            return
        try:
            u32 = ctypes.WinDLL("user32", use_last_error=True)
            u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
            u32.PostMessageW.restype = wintypes.BOOL
            u32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
            u32.PostThreadMessageW.restype = wintypes.BOOL
            if self._hwnd:
                u32.PostMessageW(wintypes.HWND(self._hwnd), WM_CLOSE, 0, 0)
            u32.PostThreadMessageW(wintypes.DWORD(self._thread_id), WM_QUIT, 0, 0)
        except Exception:
            pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None

    def _dispatch_async(self, reason: str) -> None:
        threading.Thread(
            target=self._on_event,
            args=(reason,),
            name=f"power-recal-{reason}",
            daemon=True,
        ).start()

    def _run_message_loop(self) -> None:
        try:
            u32 = ctypes.WinDLL("user32", use_last_error=True)
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.GetCurrentThreadId.argtypes = []
            k32.GetCurrentThreadId.restype = wintypes.DWORD
            self._thread_id = int(k32.GetCurrentThreadId())

            lresult_t = ctypes.c_ssize_t
            wparam_t = ctypes.c_size_t
            lparam_t = ctypes.c_ssize_t
            WNDPROC = ctypes.WINFUNCTYPE(lresult_t, wintypes.HWND, wintypes.UINT, wparam_t, lparam_t)

            class WNDCLASSW(ctypes.Structure):
                _fields_ = [
                    ("style", wintypes.UINT),
                    ("lpfnWndProc", WNDPROC),
                    ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int),
                    ("hInstance", wintypes.HANDLE),
                    ("hIcon", wintypes.HANDLE),
                    ("hCursor", wintypes.HANDLE),
                    ("hbrBackground", wintypes.HANDLE),
                    ("lpszMenuName", wintypes.LPCWSTR),
                    ("lpszClassName", wintypes.LPCWSTR),
                ]

            k32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
            k32.GetModuleHandleW.restype = wintypes.HMODULE
            u32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wparam_t, lparam_t]
            u32.DefWindowProcW.restype = lresult_t
            u32.DestroyWindow.argtypes = [wintypes.HWND]
            u32.DestroyWindow.restype = wintypes.BOOL
            u32.PostQuitMessage.argtypes = [ctypes.c_int]
            u32.PostQuitMessage.restype = None
            u32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
            u32.RegisterClassW.restype = wintypes.ATOM
            u32.CreateWindowExW.argtypes = [
                wintypes.DWORD,
                wintypes.LPCWSTR,
                wintypes.LPCWSTR,
                wintypes.DWORD,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                wintypes.HWND,
                wintypes.HMENU,
                wintypes.HINSTANCE,
                wintypes.LPVOID,
            ]
            u32.CreateWindowExW.restype = wintypes.HWND
            u32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
            u32.GetMessageW.restype = wintypes.BOOL
            u32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
            u32.TranslateMessage.restype = wintypes.BOOL
            u32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
            u32.DispatchMessageW.restype = lresult_t

            def _wnd_proc(hwnd, msg, wparam, lparam):
                if msg == WM_POWERBROADCAST and wparam in (PBT_APMRESUMEAUTOMATIC, PBT_APMRESUMESUSPEND):
                    self._dispatch_async("power_resume")
                    return 1
                if msg == WM_TIMECHANGE:
                    self._dispatch_async("time_change")
                    return 0
                if msg == WM_CLOSE:
                    u32.DestroyWindow(hwnd)
                    return 0
                if msg == WM_DESTROY:
                    u32.PostQuitMessage(0)
                    return 0
                return u32.DefWindowProcW(hwnd, msg, wparam, lparam)

            self._wndproc_ref = WNDPROC(_wnd_proc)
            hinst = k32.GetModuleHandleW(None)
            cls_name = f"RebuttalSidecarPowerMsg_{os.getpid()}_{self._thread_id}"
            wc = WNDCLASSW()
            wc.lpfnWndProc = self._wndproc_ref
            wc.hInstance = hinst
            wc.lpszClassName = cls_name
            u32.RegisterClassW(ctypes.byref(wc))

            hwnd_message = wintypes.HWND(ctypes.c_void_p(-3).value)
            hwnd = u32.CreateWindowExW(0, cls_name, "RebuttalSidecarPowerMonitor", 0, 0, 0, 0, 0, hwnd_message, None, hinst, None)
            self._hwnd = int(hwnd) if hwnd else 0
            self._ready.set()
            if not hwnd or self._stop_requested:
                return

            msg = wintypes.MSG()
            while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                u32.TranslateMessage(ctypes.byref(msg))
                u32.DispatchMessageW(ctypes.byref(msg))
        except Exception:
            self._ready.set()


def _resolve_resource_path(rel: str) -> Path:
    """Locate bundled web/ or assets/ resources in dev, PyInstaller, and Nuitka modes."""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / rel)
    here = Path(__file__).resolve().parent
    candidates.append(here / rel)
    candidates.append(here.parent / rel)
    candidates.append(Path(sys.executable).resolve().parent / rel)
    for cand in candidates:
        if cand.exists():
            return cand
    return here.parent / rel


class WindowBridge:
    """JS-accessible window controls and DPI-aware frameless edge resize API."""

    def __init__(self, win_getter, allow_close_flag: list[bool] | None = None) -> None:
        self._get_win = win_getter
        self._allow_close = allow_close_flag if allow_close_flag is not None else [False]
        self._resize_ctx: dict | None = None

    def _run_on_form(self, fn):
        win = self._get_win()
        if win is None:
            return None
        try:
            from System import Action
            from webview.platforms.winforms import BrowserView

            form = BrowserView.instances.get(win.uid)
            if form is None:
                return None
            if form.InvokeRequired:
                box: list = [None]
                form.Invoke(Action(lambda: box.__setitem__(0, fn(form))))
                return box[0]
            return fn(form)
        except Exception:
            return None

    def minimize(self) -> None:
        win = self._get_win()
        if win is not None:
            win.minimize()

    def toggle_maximize(self) -> dict:
        def _toggle(form) -> bool:
            import System.Windows.Forms as WinForms

            if form.WindowState == WinForms.FormWindowState.Maximized:
                form.WindowState = WinForms.FormWindowState.Normal
                return False
            form.MaximizedBounds = WinForms.Screen.FromControl(form).WorkingArea
            form.WindowState = WinForms.FormWindowState.Maximized
            return True

        maximized = self._run_on_form(_toggle)
        return {"maximized": bool(maximized)}

    def get_state(self) -> dict:
        def _state_fn(form) -> bool:
            import System.Windows.Forms as WinForms

            return form.WindowState == WinForms.FormWindowState.Maximized

        maximized = self._run_on_form(_state_fn)
        return {"maximized": bool(maximized)}

    def close(self) -> None:
        self._allow_close[0] = True
        win = self._get_win()
        if win is None:
            return
        try:
            closed_on_sta = self._run_on_form(lambda form: (form.Close(), True)[1])
            if closed_on_sta:
                return
        except Exception:
            pass
        try:
            win.destroy()
        except Exception:
            pass

    def begin_resize(self, edge: str) -> bool:
        if edge not in ("n", "s", "e", "w", "nw", "ne", "sw", "se"):
            return False

        def _capture(form) -> dict | None:
            import System.Windows.Forms as WinForms

            if form.WindowState == WinForms.FormWindowState.Maximized:
                return None
            pt = wintypes.POINT()
            rect = wintypes.RECT()
            hwnd = form.Handle.ToInt32()
            ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
            ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
            return {
                "edge": edge,
                "hwnd": hwnd,
                "cx": pt.x,
                "cy": pt.y,
                "left": rect.left,
                "top": rect.top,
                "right": rect.right,
                "bottom": rect.bottom,
                "min_w": int(form.MinimumSize.Width) or 900,
                "min_h": int(form.MinimumSize.Height) or 600,
            }

        self._resize_ctx = self._run_on_form(_capture)
        return self._resize_ctx is not None

    def step_resize(self) -> bool:
        ctx = self._resize_ctx
        if not ctx:
            return False
        pt = wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
        dx = pt.x - ctx["cx"]
        dy = pt.y - ctx["cy"]

        left, top, right, bottom = ctx["left"], ctx["top"], ctx["right"], ctx["bottom"]
        edge = ctx["edge"]
        min_w, min_h = ctx["min_w"], ctx["min_h"]

        if "w" in edge:
            left = min(left + dx, right - min_w)
        if "e" in edge:
            right = max(right + dx, left + min_w)
        if "n" in edge:
            top = min(top + dy, bottom - min_h)
        if "s" in edge:
            bottom = max(bottom + dy, top + min_h)

        ctypes.windll.user32.MoveWindow(ctx["hwnd"], left, top, right - left, bottom - top, True)
        return True

    def end_resize(self) -> None:
        self._resize_ctx = None


def _configure_seamless_winforms(win, icon_path: Path, allow_close_flag: list[bool] | None = None) -> None:
    """Enable native WebView2 drag-regions, Win11 rounded corners, close prompt intercept, and custom icon."""
    try:
        from System import Action
        from System.Drawing import Icon
        from webview.platforms.winforms import BrowserView, DwmSetWindowAttribute

        form = BrowserView.instances.get(win.uid)
        if form is None:
            return
        close_flag = allow_close_flag if allow_close_flag is not None else [False]

        def _apply() -> None:
            import System.Windows.Forms as WinForms

            hwnd = form.Handle.ToInt32()
            # DWMWA_WINDOW_CORNER_PREFERENCE (33) = DWMWCP_ROUND (2) on Win11
            try:
                DwmSetWindowAttribute(hwnd, 33, 2)
            except Exception:
                pass
            if icon_path.is_file():
                try:
                    form.Icon = Icon(str(icon_path))
                except Exception:
                    pass

            try:
                form.MaximizedBounds = WinForms.Screen.FromControl(form).WorkingArea
            except Exception:
                pass

            last_max = [form.WindowState == WinForms.FormWindowState.Maximized]
            last_min = [form.WindowState == WinForms.FormWindowState.Minimized]

            def _sync_bounds(_sender, _args) -> None:
                try:
                    if form.WindowState != WinForms.FormWindowState.Maximized:
                        form.MaximizedBounds = WinForms.Screen.FromControl(form).WorkingArea
                except Exception:
                    pass

            def _on_size_changed(_sender, _args) -> None:
                try:
                    is_max = form.WindowState == WinForms.FormWindowState.Maximized
                    is_min = form.WindowState == WinForms.FormWindowState.Minimized
                    if is_max != last_max[0] or is_min != last_min[0]:
                        last_max[0] = is_max
                        last_min[0] = is_min
                        js = (
                            "window.dispatchEvent(new CustomEvent('rs-win-state',"
                            f"{{detail:{{maximized:{'true' if is_max else 'false'},"
                            f"minimized:{'true' if is_min else 'false'}}}}}))"
                        )
                        threading.Thread(
                            target=lambda: win.evaluate_js(js),
                            daemon=True,
                        ).start()
                except Exception:
                    pass

            def _on_form_closing(_sender, args) -> None:
                try:
                    if close_flag[0]:
                        return
                    reason = str(getattr(args, "CloseReason", ""))
                    if reason in ("WindowsShutDown", "TaskManagerClosing", "ApplicationExitCall"):
                        return
                    args.Cancel = True
                    threading.Thread(
                        target=lambda: win.evaluate_js("window.dispatchEvent(new CustomEvent('rs-close-request'))"),
                        daemon=True,
                    ).start()
                except Exception:
                    pass

            form.LocationChanged += _sync_bounds
            form.SizeChanged += _on_size_changed
            form.FormClosing += _on_form_closing

            wv = getattr(form, "webview", None)
            if wv is None:
                return
            cwv2 = getattr(wv, "CoreWebView2", None)
            if cwv2 is not None:
                cwv2.Settings.IsNonClientRegionSupportEnabled = True
            else:
                def _on_ready(sender, args) -> None:
                    if getattr(args, "IsSuccess", False) and sender.CoreWebView2 is not None:
                        sender.CoreWebView2.Settings.IsNonClientRegionSupportEnabled = True

                wv.CoreWebView2InitializationCompleted += _on_ready

        if form.InvokeRequired:
            form.Invoke(Action(_apply))
        else:
            _apply()
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rebuttal Sidecar — Local LaTeX Rebuttal & Patent Companion")
    parser.add_argument("workspace", nargs="?", default="", help="Project root or docs/manuscripts directory")
    parser.add_argument("--headless", action="store_true", help="Run local HTTP/SSE server without PyWebView window")
    parser.add_argument("--port", type=int, default=0, help="Local port to bind (default: random free port)")
    parser.add_argument("--check-reminders", action="store_true", help="Check patent deadlines and send due reminders")
    parser.add_argument("--mcp", action="store_true", help="Run standard MCP server over stdio JSON-RPC")
    parser.add_argument("--standalone", action="store_true", help="Do not proxy --mcp to a running desktop instance")
    parser.add_argument("--connect-url", default="", help="Explicit HTTP /mcp endpoint URL for --mcp proxy mode")
    parser.add_argument("--allow-multi", action="store_true", help="Allow multiple desktop GUI instances")
    parser.add_argument("--modules", default="", help="Comma-separated enabled modules override (paper,patent)")
    args = parser.parse_args(argv)

    if not args.mcp:
        _enable_crash_capture()
        if sys.stdout is None:
            sys.stdout = open(os.devnull, "w", encoding="utf-8")
        if sys.stderr is None:
            sys.stderr = open(os.devnull, "w", encoding="utf-8")
    elif sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    web_dir = _resolve_resource_path("web")

    if args.mcp:
        return run_stdio_mcp_server(
            app_factory=lambda: SidecarApp(
                config=AppConfig(cli_modules=args.modules),
                web_dir=web_dir,
                initial_workspace=args.workspace,
                enable_watchers=False,
            ),
            connect_url=args.connect_url,
            runtime_path=default_runtime_path(),
            standalone=args.standalone,
        )

    if args.check_reminders:
        cfg = AppConfig(cli_modules=args.modules)
        if not cfg.is_module_enabled("patent"):
            print("Patent module disabled; skipping reminder check.", flush=True)
            return 0
        summary = run_reminder_check(cfg, force=False)
        print(f"Patent reminder check: checked={summary['checked']} notified={summary['notified']}", flush=True)
        return 0

    if not args.headless and not args.allow_multi:
        if not _acquire_single_instance_mutex(args.workspace):
            return 0

    if not args.headless:
        _register_win_restart_and_appid()

    icon_path = _resolve_resource_path("assets/icon.ico")

    app = SidecarApp(
        config=AppConfig(cli_modules=args.modules),
        web_dir=web_dir,
        initial_workspace=args.workspace,
    )
    app.desktop_name = _get_win32_desktop_name()
    port = app.start(host="127.0.0.1", port=args.port)
    url = f"http://127.0.0.1:{port}"

    reminder_scheduler: PowerAwareReminderScheduler | None = None
    power_monitor: Win32PowerMonitor | None = None
    reminder_lock = threading.Lock()

    def _sync_patent_scheduler(features: dict | None = None) -> None:
        nonlocal reminder_scheduler, power_monitor
        enabled = (features or app.get_features_payload()).get("enabled", {})
        patent_on = bool(enabled.get("patent", False))
        with reminder_lock:
            if patent_on:
                if reminder_scheduler is None:
                    reminder_scheduler = PowerAwareReminderScheduler(
                        config=app.config,
                        on_alerts_fired=lambda _sum: app.broker.publish("PATENT_UPDATED", app.get_patent_state_payload()),
                    )
                    power_monitor = Win32PowerMonitor(on_event=lambda reason: reminder_scheduler.recalibrate(reason))
                reminder_scheduler.start()
                power_monitor.start()
            else:
                if power_monitor is not None:
                    power_monitor.stop()
                if reminder_scheduler is not None:
                    reminder_scheduler.stop()

    app.on_modules_changed = _sync_patent_scheduler
    _sync_patent_scheduler()

    def _shutdown_services() -> None:
        with reminder_lock:
            if power_monitor is not None:
                power_monitor.stop()
            if reminder_scheduler is not None:
                reminder_scheduler.stop()
        app.stop()

    if args.headless:
        print(f"Rebuttal Sidecar headless server listening on {url}", flush=True)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        finally:
            _shutdown_services()
        return 0

    import webview

    webview.settings["ALLOW_DOWNLOADS"] = True
    window_holder: list[webview.Window] = []

    def _run_sta_dialog(dialog_mode, **kwargs) -> str | None:
        if not window_holder:
            return None
        win = window_holder[0]
        result_box: list[str | None] = [None]

        def _open_on_sta() -> None:
            selected = win.create_file_dialog(dialog_mode, **kwargs)
            if isinstance(selected, (list, tuple)):
                result_box[0] = selected[0] if selected else None
            else:
                result_box[0] = str(selected) if selected else None

        # WinForms IFileDialog requires execution on the GUI STA thread.
        try:
            from System import Action
            from webview.platforms.winforms import BrowserView

            form = BrowserView.instances.get(win.uid)
            if form is not None and form.InvokeRequired:
                form.Invoke(Action(_open_on_sta))
                return result_box[0]
        except Exception:
            pass

        _open_on_sta()
        return result_box[0]

    def choose_folder() -> str | None:
        initial_dir = app.workspace_info.get("project_root") or str(Path.home())
        folder_mode = getattr(webview, "FOLDER_DIALOG", None) or webview.FileDialog.FOLDER
        return _run_sta_dialog(folder_mode, directory=initial_dir)

    def choose_image_file() -> str | None:
        initial_dir = app.active_patent_dir or app.workspace_info.get("project_root") or str(Path.home())
        open_mode = getattr(webview, "OPEN_DIALOG", None) or webview.FileDialog.OPEN
        return _run_sta_dialog(
            open_mode,
            directory=initial_dir,
            file_types=("Image files (*.png;*.jpg;*.jpeg;*.svg;*.webp;*.bmp)", "All files (*.*)"),
        )

    def choose_save_file(
        default_filename: str = "",
        initial_dir: str = "",
        file_types: tuple[str, ...] = ("All files (*.*)",),
    ) -> str | None:
        base_dir = initial_dir or app.active_patent_dir or app.workspace_info.get("project_root") or str(Path.home())
        save_mode = getattr(webview, "SAVE_DIALOG", None) or webview.FileDialog.SAVE
        return _run_sta_dialog(
            save_mode,
            directory=base_dir,
            save_filename=default_filename,
            file_types=file_types,
        )

    def _focus_desktop_window() -> bool:
        if not window_holder:
            return False
        win = window_holder[0]

        def _bring_front() -> bool:
            try:
                import System.Windows.Forms as WinForms
                from webview.platforms.winforms import BrowserView

                form = BrowserView.instances.get(win.uid)
                if form is None or bool(getattr(form, "IsDisposed", False)):
                    return False
                u32 = ctypes.WinDLL("user32", use_last_error=True)
                u32.IsWindow.argtypes = [wintypes.HWND]
                u32.IsWindow.restype = wintypes.BOOL
                u32.SetForegroundWindow.argtypes = [wintypes.HWND]
                u32.SetForegroundWindow.restype = wintypes.BOOL
                hwnd_val = int(form.Handle.ToInt64())
                if not hwnd_val or not u32.IsWindow(wintypes.HWND(hwnd_val)):
                    return False
                if form.WindowState == WinForms.FormWindowState.Minimized:
                    form.WindowState = WinForms.FormWindowState.Normal
                form.Show()
                form.Activate()
                form.TopMost = True
                form.TopMost = False
                u32.SetForegroundWindow(wintypes.HWND(hwnd_val))
                return True
            except Exception:
                return False

        try:
            from System import Action
            from webview.platforms.winforms import BrowserView

            form = BrowserView.instances.get(win.uid)
            if form is None or bool(getattr(form, "IsDisposed", False)):
                return False
            if form.InvokeRequired:
                box = [False]
                form.Invoke(Action(lambda: box.__setitem__(0, _bring_front())))
                return bool(box[0])
        except Exception:
            pass
        return _bring_front()

    app.folder_dialog_fn = choose_folder
    app.file_dialog_fn = choose_image_file
    app.save_dialog_fn = choose_save_file
    app.focus_window_fn = _focus_desktop_window
    allow_close_flag = [False]
    bridge = WindowBridge(lambda: window_holder[0] if window_holder else None, allow_close_flag)
    app.request_exit_fn = bridge.close
    window = webview.create_window(
        "Rebuttal Sidecar",
        url,
        width=1440,
        height=900,
        min_size=(1024, 680),
        frameless=True,
        easy_drag=False,
        shadow=True,
        background_color="#EEF2F6",
        text_select=True,
        js_api=bridge,
    )
    window_holder.append(window)
    window.events.shown += lambda: _configure_seamless_winforms(window, icon_path, allow_close_flag)
    window.events.closed += _shutdown_services
    start_kwargs: dict = {}
    if icon_path.is_file():
        start_kwargs["icon"] = str(icon_path)
    webview.start(**start_kwargs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
