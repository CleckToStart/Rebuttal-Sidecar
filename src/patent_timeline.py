"""Patent lifecycle stages, CNIPA annual fee scheduler, Windows reminder task, and optional SMTP notifier."""

from __future__ import annotations

import calendar
import ctypes
import json
import os
import smtplib
import sys
import threading
import time
from ctypes import wintypes
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Callable

from config import AppConfig
from proc_utils import run_cmd

APP_USER_MODEL_ID = "CleckToStart.RebuttalSidecar.Desktop"
_TIMECHANGE_LOCK = threading.Lock()

PATENT_STAGES = (
    ("drafting", "交底撰写"),
    ("agency_review", "代理修改"),
    ("filed", "递交受理"),
    ("prelim_exam", "初审"),
    ("substantive_exam", "实审 / OA 答复"),
    ("granted", "授权维持"),
    ("expired", "届满 / 终止"),
)

PATENT_DURATIONS = {
    "invention": 20,
    "utility_model": 10,
    "design": 15,
}

# CNIPA statutory annual fee reference (RMB before fee reduction).
CNIPA_FEE_BRACKETS = {
    "invention": ((1, 3, 900), (4, 6, 1200), (7, 9, 2000), (10, 12, 4000), (13, 15, 6000), (16, 20, 8000)),
    "utility_model": ((1, 3, 600), (4, 5, 900), (6, 8, 1200), (9, 10, 2000)),
    "design": ((1, 3, 600), (4, 5, 900), (6, 8, 1200), (9, 10, 2000), (11, 15, 3000)),
}

WINDOWS_TASK_NAME = "RebuttalSidecar_PatentReminder"


def _parse_iso_date(raw: str) -> date | None:
    clean = str(raw or "").strip()[:10]
    if not clean:
        return None
    try:
        return date.fromisoformat(clean)
    except ValueError:
        return None


def _add_years(d: date, years: int) -> date:
    target_year = d.year + years
    last_day = calendar.monthrange(target_year, d.month)[1]
    return date(target_year, d.month, min(d.day, last_day))


def _add_months(d: date, months: int) -> date:
    total = d.month - 1 + months
    year = d.year + total // 12
    month = total % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(d.day, last_day))


def reference_annual_fee(patent_type: str, year_num: int, fee_reduction: int = 0) -> int:
    """Return CNIPA reference annual fee (RMB) after applying fee reduction (0, 70, 85%)."""
    brackets = CNIPA_FEE_BRACKETS.get(patent_type, CNIPA_FEE_BRACKETS["invention"])
    base = brackets[-1][2]
    for start, end, amount in brackets:
        if start <= year_num <= end:
            base = amount
            break
    pct = max(0, min(85, int(fee_reduction)))
    return round(base * (100 - pct) / 100.0)


def _severity_for_days(days_left: int, grace_end: date, ref_today: date, advance_days: int) -> str:
    if days_left < 0:
        return "grace_period" if ref_today <= grace_end else "overdue"
    if days_left <= 7:
        return "urgent"
    if days_left <= advance_days:
        return "upcoming"
    return "normal"


def compute_patent_schedule(meta: dict, today: date | None = None, advance_days: int = 30) -> dict:
    """Calculate current patent year, protection end date, upcoming CNIPA fees, and active alerts."""
    ref_today = today or date.today()
    ptype = str(meta.get("patent_type") or "invention")
    max_years = PATENT_DURATIONS.get(ptype, 20)
    reduction = int(meta.get("fee_reduction") or 0)
    filing = _parse_iso_date(str(meta.get("filing_date", "")))
    grant = _parse_iso_date(str(meta.get("grant_date", "")))
    stage = str(meta.get("stage") or "drafting")

    paid_map: dict[int, dict] = {}
    for p in meta.get("fee_payments", []) or []:
        if isinstance(p, dict) and p.get("year") is not None:
            paid_map[int(p["year"])] = p

    current_year_index = 0
    protection_end = ""
    fee_rows: list[dict] = []
    alerts: list[dict] = []

    if filing is not None:
        protection_end = _add_years(filing, max_years).isoformat()
        for y in range(1, max_years + 1):
            yr_start = _add_years(filing, y - 1)
            yr_end = _add_years(filing, y)
            if yr_start <= ref_today < yr_end:
                current_year_index = y
                break
        if current_year_index == 0 and ref_today >= _add_years(filing, max_years):
            current_year_index = max_years

        if grant is not None or stage == "granted":
            start_yr = 1
            if grant is not None:
                for y in range(1, max_years + 1):
                    if _add_years(filing, y - 1) <= grant < _add_years(filing, y):
                        start_yr = y
                        break

            for y in range(start_yr, max_years + 1):
                due = grant if (grant is not None and y == start_yr) else _add_years(filing, y - 1)
                grace_end = _add_months(due, 6)
                days_left = (due - ref_today).days
                paid_info = paid_map.get(y)
                is_paid = paid_info is not None
                severity = "paid" if is_paid else _severity_for_days(days_left, grace_end, ref_today, advance_days)
                row = {
                    "year": y,
                    "due_date": due.isoformat(),
                    "grace_end_date": grace_end.isoformat(),
                    "days_left": days_left,
                    "estimated_fee": reference_annual_fee(ptype, y, reduction),
                    "paid": is_paid,
                    "paid_at": paid_info.get("paid_at", "") if paid_info else "",
                    "paid_amount": paid_info.get("amount", "") if paid_info else "",
                    "severity": severity,
                }
                # Include all paid years, any unpaid overdue/due year, and the next 3 upcoming unpaid years.
                unpaid_future = [r for r in fee_rows if not r["paid"] and r["days_left"] >= 0]
                if is_paid or days_left <= 0 or len(unpaid_future) < 3:
                    fee_rows.append(row)
                if not is_paid and severity in ("upcoming", "urgent", "grace_period", "overdue"):
                    alerts.append(
                        {
                            "key": f"fee_y{y}_{due.isoformat()}",
                            "kind": "annual_fee",
                            "title": f"第 {y} 年度专利年费（预估 ¥{row['estimated_fee']}）",
                            "due_date": row["due_date"],
                            "days_left": days_left,
                            "severity": severity,
                        }
                    )

    for dl in meta.get("custom_deadlines", []) or []:
        if not isinstance(dl, dict) or dl.get("done"):
            continue
        due = _parse_iso_date(str(dl.get("due_date", "")))
        if due is None:
            continue
        days_left = (due - ref_today).days
        if days_left <= advance_days:
            severity = "overdue" if days_left < 0 else ("urgent" if days_left <= 7 else "upcoming")
            alerts.append(
                {
                    "key": f"dl_{dl.get('id', due.isoformat())}_{due.isoformat()}",
                    "kind": "deadline",
                    "title": str(dl.get("title") or "专利截止事项"),
                    "due_date": due.isoformat(),
                    "days_left": days_left,
                    "severity": severity,
                }
            )

    alerts.sort(key=lambda a: a["days_left"])
    unpaid = [r for r in fee_rows if not r["paid"]]
    next_fee = unpaid[0] if unpaid else None
    return {
        "current_year_index": current_year_index,
        "max_years": max_years,
        "protection_end_date": protection_end,
        "next_due_year": next_fee["year"] if next_fee else None,
        "next_due_date": next_fee["due_date"] if next_fee else "",
        "next_days_left": next_fee["days_left"] if next_fee else None,
        "fee_schedule": fee_rows,
        "active_alerts": alerts,
    }


def collect_all_patent_alerts(config: AppConfig, today: date | None = None) -> list[dict]:
    """Aggregate due/overdue annual fees and custom deadlines across reminder-enabled patents."""
    import json

    advance = int(config.reminders.get("advance_days", 30))
    all_alerts: list[dict] = []
    for entry in config.patent_history:
        if not entry.get("reminder_enabled", True):
            continue
        pdir = Path(entry["path"])
        meta_path = pdir / ".patent_meta.json"
        if not meta_path.is_file():
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        sched = compute_patent_schedule(meta, today=today, advance_days=advance)
        for alert in sched["active_alerts"]:
            all_alerts.append(
                {
                    **alert,
                    "patent_path": str(pdir),
                    "patent_name": meta.get("title") or entry.get("name") or pdir.name,
                    "key": f"{pdir.name}:{alert['key']}",
                }
            )
    all_alerts.sort(key=lambda a: a["days_left"])
    return all_alerts


def list_patent_reminder_overview(config: AppConfig, today: date | None = None) -> list[dict]:
    """Return all registered patents with reminder switch state, next due fee, and alert count."""
    import json

    advance = int(config.reminders.get("advance_days", 30))
    rows: list[dict] = []
    for entry in config.patent_history:
        pdir = Path(entry["path"])
        meta_path = pdir / ".patent_meta.json"
        meta: dict = {}
        if meta_path.is_file():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                meta = {}
        sched = compute_patent_schedule(meta, today=today, advance_days=advance) if meta else {
            "next_due_date": "",
            "next_days_left": None,
            "active_alerts": [],
        }
        custom_pending = sum(
            1
            for dl in (meta.get("custom_deadlines") or [])
            if isinstance(dl, dict) and not dl.get("done")
        )
        rows.append(
            {
                "path": str(pdir),
                "name": meta.get("title") or entry.get("name") or pdir.name,
                "patent_type": meta.get("patent_type") or entry.get("patent_type") or "invention",
                "stage": meta.get("stage") or entry.get("stage") or "drafting",
                "reminder_enabled": bool(entry.get("reminder_enabled", True)),
                "next_due_date": sched.get("next_due_date") or "",
                "next_days_left": sched.get("next_days_left"),
                "active_alert_count": len(sched.get("active_alerts") or []),
                "custom_deadline_count": custom_pending,
            }
        )
    return rows


def _reminder_command_line() -> str:
    if getattr(sys, "frozen", False) or "__compiled__" in globals():
        return f'"{sys.executable}" --check-reminders'
    py_exe = Path(sys.executable)
    pyw_exe = py_exe.with_name("pythonw.exe")
    runner = pyw_exe if pyw_exe.is_file() else py_exe
    main_py = Path(__file__).resolve().parent / "main.py"
    return f'"{runner}" "{main_py}" --check-reminders'


_TASK_STATUS_LOCK = threading.Lock()
_TASK_STATUS_CACHE: tuple[float, bool] | None = None
_TASK_STATUS_TTL_SEC = 60.0


def get_windows_reminder_task_status(force_refresh: bool = False) -> bool:
    global _TASK_STATUS_CACHE
    if os.name != "nt":
        return False
    now = time.monotonic()
    with _TASK_STATUS_LOCK:
        if not force_refresh and _TASK_STATUS_CACHE is not None:
            ts, val = _TASK_STATUS_CACHE
            if (now - ts) < _TASK_STATUS_TTL_SEC:
                return val
    res = run_cmd(["schtasks", "/Query", "/TN", WINDOWS_TASK_NAME], timeout=10)
    ok = res.returncode == 0
    with _TASK_STATUS_LOCK:
        _TASK_STATUS_CACHE = (time.monotonic(), ok)
    return ok


def set_windows_reminder_task(enabled: bool, daily_time: str = "09:30") -> dict:
    """Create or delete a non-admin daily Windows Scheduled Task for patent deadline reminders."""
    global _TASK_STATUS_CACHE
    if os.name != "nt":
        return {"enabled": False, "supported": False, "message": "仅支持 Windows 计划任务"}

    clean_time = daily_time.strip() or "09:30"
    if len(clean_time) != 5 or clean_time[2] != ":":
        clean_time = "09:30"

    if not enabled:
        run_cmd(["schtasks", "/Delete", "/F", "/TN", WINDOWS_TASK_NAME], timeout=10)
        with _TASK_STATUS_LOCK:
            _TASK_STATUS_CACHE = (time.monotonic(), False)
        return {"enabled": False, "supported": True, "message": "已关闭 Windows 每日定时提醒"}

    tr = _reminder_command_line()
    res = run_cmd(
        ["schtasks", "/Create", "/F", "/SC", "DAILY", "/ST", clean_time, "/TN", WINDOWS_TASK_NAME, "/TR", tr],
        timeout=15,
    )
    if res.returncode == 0:
        with _TASK_STATUS_LOCK:
            _TASK_STATUS_CACHE = (time.monotonic(), True)
    if res.returncode != 0:
        raise RuntimeError(f"创建 Windows 计划任务失败: {res.stderr.strip() or res.stdout.strip()}")
    return {"enabled": True, "supported": True, "daily_time": clean_time, "message": f"已注册每日 {clean_time} 专利缴费提醒任务"}


def _send_notify_icon_balloon(title: str, body: str) -> bool:
    """Fallback WinForms system tray balloon notification when WinRT Toast is unavailable."""
    if os.name != "nt":
        return False
    try:
        try:
            import clr
        except Exception:
            os.environ["PYTHONNET_RUNTIME"] = "coreclr"
            import clr

        clr.AddReference("System.Windows.Forms")
        clr.AddReference("System.Drawing")
        import time as _time
        import System.Windows.Forms as WinForms
        from System.Drawing import SystemIcons

        notify = WinForms.NotifyIcon()
        notify.Icon = SystemIcons.Information
        notify.BalloonTipTitle = title[:60]
        notify.BalloonTipText = body[:240]
        notify.Visible = True
        notify.ShowBalloonTip(6000)
        WinForms.Application.DoEvents()
        _time.sleep(0.3)
        notify.Visible = False
        notify.Dispose()
        return True
    except Exception:
        return False


def _resolve_notify_icon_path(icon_path: Path | None = None) -> Path | None:
    """Locate the application .ico file for native Win32 desktop notifications."""
    if icon_path is not None and icon_path.is_file():
        return icon_path
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "assets" / "icon.ico")
    candidates.append(Path(__file__).resolve().parent.parent / "assets" / "icon.ico")
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def _send_win32_shell_notify(
    title: str,
    body: str,
    icon_path: Path | None = None,
    linger_sec: float = 3.5,
) -> bool:
    """Show a native in-process Windows desktop notification via Shell_NotifyIconW (zero child processes)."""
    if os.name != "nt":
        return False

    class _GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class _NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("hWnd", wintypes.HWND),
            ("uID", wintypes.UINT),
            ("uFlags", wintypes.UINT),
            ("uCallbackMessage", wintypes.UINT),
            ("hIcon", wintypes.HICON),
            ("szTip", ctypes.c_wchar * 128),
            ("dwState", wintypes.DWORD),
            ("dwStateMask", wintypes.DWORD),
            ("szInfo", ctypes.c_wchar * 256),
            ("uTimeoutOrVersion", wintypes.UINT),
            ("szInfoTitle", ctypes.c_wchar * 64),
            ("dwInfoFlags", wintypes.DWORD),
            ("guidItem", _GUID),
            ("hBalloonIcon", wintypes.HICON),
        ]

    NIM_ADD = 0x00000000
    NIM_DELETE = 0x00000002
    NIF_ICON = 0x00000002
    NIF_TIP = 0x00000004
    NIF_INFO = 0x00000010
    NIIF_INFO = 0x00000001
    IMAGE_ICON = 1
    LR_LOADFROMFILE = 0x0010
    LR_DEFAULTSIZE = 0x0040
    IDI_INFORMATION = 32516

    done_event = threading.Event()
    result = {"ok": False}
    resolved_icon = _resolve_notify_icon_path(icon_path)
    safe_title = str(title or "Rebuttal Sidecar")[:63]
    safe_body = str(body or "")[:255]

    def _worker() -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)

        user32.CreateWindowExW.argtypes = [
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
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.DestroyWindow.argtypes = [wintypes.HWND]
        user32.DestroyWindow.restype = wintypes.BOOL
        user32.LoadImageW.argtypes = [
            wintypes.HINSTANCE,
            wintypes.LPCWSTR,
            wintypes.UINT,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        user32.LoadImageW.restype = wintypes.HANDLE
        user32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
        user32.LoadIconW.restype = wintypes.HICON
        user32.DestroyIcon.argtypes = [wintypes.HICON]
        user32.DestroyIcon.restype = wintypes.BOOL
        shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(_NOTIFYICONDATAW)]
        shell32.Shell_NotifyIconW.restype = wintypes.BOOL

        hwnd = None
        hicon = None
        owns_icon = False
        added = False
        nid = _NOTIFYICONDATAW()
        try:
            hwnd = user32.CreateWindowExW(
                0,
                "STATIC",
                "RebuttalSidecarNotify",
                0,
                0,
                0,
                0,
                0,
                None,
                None,
                None,
                None,
            )
            if not hwnd:
                return

            if resolved_icon is not None:
                hicon = user32.LoadImageW(
                    None,
                    str(resolved_icon),
                    IMAGE_ICON,
                    0,
                    0,
                    LR_LOADFROMFILE | LR_DEFAULTSIZE,
                )
                if hicon:
                    owns_icon = True
            if not hicon:
                hicon = user32.LoadIconW(None, ctypes.c_void_p(IDI_INFORMATION))

            nid.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
            nid.hWnd = hwnd
            nid.uID = 1001
            nid.uFlags = NIF_ICON | NIF_TIP | NIF_INFO
            nid.hIcon = hicon
            nid.szTip = "Rebuttal Sidecar"
            nid.szInfoTitle = safe_title
            nid.szInfo = safe_body
            nid.dwInfoFlags = NIIF_INFO

            added = bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)))
            result["ok"] = added
        except Exception:
            result["ok"] = False
        finally:
            done_event.set()

        if added:
            try:
                time.sleep(max(0.2, float(linger_sec)))
            finally:
                try:
                    shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
                except Exception:
                    pass

        if hwnd:
            try:
                user32.DestroyWindow(hwnd)
            except Exception:
                pass
        if hicon and owns_icon:
            try:
                user32.DestroyIcon(hicon)
            except Exception:
                pass

    thread = threading.Thread(target=_worker, name="win32-notify-balloon", daemon=True)
    thread.start()
    done_event.wait(timeout=3.0)
    return bool(result["ok"])


def send_windows_toast(title: str, body: str, icon_path: Path | None = None) -> bool:
    """Display native Windows desktop notification in-process without spawning PowerShell."""
    if os.name != "nt":
        return False
    if _send_win32_shell_notify(title, body, icon_path=icon_path):
        return True
    return _send_notify_icon_balloon(title, body)


def send_windows_balloon(title: str, body: str, icon_path: Path | None = None) -> bool:
    """Backward-compatible wrapper routing desktop reminders through WinRT Toast first."""
    return send_windows_toast(title, body, icon_path=icon_path)


def send_smtp_reminder(smtp_cfg: dict, subject: str, body: str) -> None:
    """Send optional SMTP reminder email when configured by user."""
    host = str(smtp_cfg.get("host", "")).strip()
    port = int(smtp_cfg.get("port") or 465)
    username = str(smtp_cfg.get("username", "")).strip()
    password = str(smtp_cfg.get("password", "")).strip()
    to_email = str(smtp_cfg.get("to_email", "")).strip()
    if not (host and username and password and to_email):
        raise ValueError("SMTP 服务器、账号、授权码或收件人不能为空")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = username
    msg["To"] = to_email
    msg.set_content(body)

    if smtp_cfg.get("ssl", True):
        with smtplib.SMTP_SSL(host, port, timeout=15) as server:
            server.login(username, password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=15) as server:
            server.starttls()
            server.login(username, password)
            server.send_message(msg)


def run_reminder_check(config: AppConfig, force: bool = False, today: date | None = None) -> dict:
    """Scan all registered patents and trigger daily-deduplicated desktop/email notifications."""
    ref_today = today or date.today()
    today_iso = ref_today.isoformat()
    alerts = collect_all_patent_alerts(config, today=ref_today)
    last_notified = dict(config.reminders.get("last_notified") or {})

    pending = alerts if force else [a for a in alerts if last_notified.get(a["key"]) != today_iso]
    if not pending and not force:
        return {"checked": len(alerts), "notified": 0, "balloon_sent": False, "email_sent": False}

    if pending:
        lines = [
            f"- {a['patent_name']}：{a['title']}（{'已逾期 ' + str(-a['days_left']) + ' 天' if a['days_left'] < 0 else '剩余 ' + str(a['days_left']) + ' 天'}）"
            for a in pending[:5]
        ]
        summary_body = "\n".join(lines)
        title = f"Rebuttal Sidecar · {len(pending)} 项专利提醒"
    else:
        summary_body = "当前所有已登记专利均无即将到期的年费或截止节点（测试通知）。"
        title = "Rebuttal Sidecar · 专利提醒服务测试"

    balloon_ok = send_windows_toast(title, summary_body)
    email_ok = False
    smtp_cfg = config.reminders.get("smtp") or {}
    if smtp_cfg.get("enabled") and (pending or force):
        try:
            send_smtp_reminder(smtp_cfg, title, summary_body)
            email_ok = True
        except Exception:
            email_ok = False

    update_payload: dict = {"last_check_date": today_iso}
    if pending:
        for a in pending:
            last_notified[a["key"]] = today_iso
        # Keep only today's / recent entries to avoid unbounded config growth.
        cutoff = (ref_today - timedelta(days=30)).isoformat()
        cleaned = {k: v for k, v in last_notified.items() if v >= cutoff}
        update_payload["last_notified"] = cleaned
    if not force or pending:
        config.update_reminders(update_payload)

    return {
        "checked": len(alerts),
        "notified": len(pending),
        "balloon_sent": balloon_ok,
        "email_sent": email_ok,
        "alerts": pending,
    }


def compute_next_reminder_utc(config: AppConfig, now_utc: datetime | None = None) -> datetime:
    """Compute the next absolute UTC timestamp for daily reminder execution."""
    ref_utc = now_utc or datetime.now(timezone.utc)
    if ref_utc.tzinfo is None:
        ref_utc = ref_utc.replace(tzinfo=timezone.utc)
    ref_local = ref_utc.astimezone()

    clean_time = str(config.reminders.get("daily_time") or "09:30").strip()
    hh, mm = 9, 30
    if len(clean_time) == 5 and clean_time[2] == ":":
        try:
            hh = max(0, min(23, int(clean_time[:2])))
            mm = max(0, min(59, int(clean_time[3:])))
        except ValueError:
            hh, mm = 9, 30

    target_local = ref_local.replace(hour=hh, minute=mm, second=0, microsecond=0)
    already_checked_today = str(config.reminders.get("last_check_date") or "") == ref_local.date().isoformat()
    if target_local <= ref_local or already_checked_today:
        target_local = target_local + timedelta(days=1)
    return target_local.astimezone(timezone.utc)


class PowerAwareReminderScheduler:
    """Event-driven reminder scheduler anchored to absolute UTC target timestamps."""

    def __init__(
        self,
        config: AppConfig,
        on_alerts_fired: Callable[[dict], None] | None = None,
    ) -> None:
        self._config = config
        self._on_alerts_fired = on_alerts_fired
        self._lock = threading.Lock()
        self._wake_event = threading.Event()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        saved_iso = str(config.reminders.get("next_target_utc") or "").strip()
        parsed_target: datetime | None = None
        if saved_iso:
            try:
                parsed_target = datetime.fromisoformat(saved_iso)
                if parsed_target.tzinfo is None:
                    parsed_target = parsed_target.replace(tzinfo=timezone.utc)
            except ValueError:
                parsed_target = None
        self.next_target_utc: datetime = parsed_target or compute_next_reminder_utc(config)

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop,
            name="power-aware-reminder",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            with self._lock:
                target = self.next_target_utc
            now_utc = datetime.now(timezone.utc)
            wait_sec = max(0.0, (target - now_utc).total_seconds())
            # Re-arm cleanly on wake/timechange signals rather than polling with sleep loops.
            self._wake_event.wait(timeout=wait_sec)
            self._wake_event.clear()
            if self._stop_event.is_set():
                break
            self.recalibrate(reason="timer")

    def recalibrate(self, reason: str = "manual", now_utc: datetime | None = None) -> dict:
        """Evaluate whether a target UTC deadline elapsed (e.g., after sleep/wake) and re-arm next target."""
        ref_utc = now_utc or datetime.now(timezone.utc)
        if ref_utc.tzinfo is None:
            ref_utc = ref_utc.replace(tzinfo=timezone.utc)
        ref_local = ref_utc.astimezone()
        local_today = ref_local.date()

        summary = {"checked": 0, "notified": 0, "balloon_sent": False, "email_sent": False, "reason": reason}
        with self._lock:
            clean_time = str(self._config.reminders.get("daily_time") or "09:30").strip()
            hh, mm = 9, 30
            if len(clean_time) == 5 and clean_time[2] == ":":
                try:
                    hh = max(0, min(23, int(clean_time[:2])))
                    mm = max(0, min(59, int(clean_time[3:])))
                except ValueError:
                    hh, mm = 9, 30
            today_slot_local = ref_local.replace(hour=hh, minute=mm, second=0, microsecond=0)
            already_checked_today = str(self._config.reminders.get("last_check_date") or "") == local_today.isoformat()
            past_due = ref_utc >= self.next_target_utc or (ref_local >= today_slot_local and not already_checked_today)

            if past_due and not already_checked_today:
                summary = {**run_reminder_check(self._config, force=False, today=local_today), "reason": reason}

            self.next_target_utc = compute_next_reminder_utc(self._config, now_utc=ref_utc)
            self._config.update_reminders({"next_target_utc": self.next_target_utc.isoformat()})

        if summary.get("notified", 0) > 0 and self._on_alerts_fired is not None:
            try:
                self._on_alerts_fired(summary)
            except Exception:
                pass
        self._wake_event.set()
        return summary
