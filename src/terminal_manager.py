"""Pure-Python Windows ConPTY pseudo-terminal session manager (zero native deps)."""

from __future__ import annotations

import codecs
import ctypes
import os
import queue
import shutil
import threading
import time
import uuid
from collections import deque
from ctypes import wintypes
from pathlib import Path
from typing import Any

from proc_utils import assign_handle_to_job

EXTENDED_STARTUPINFO_PRESENT = 0x00080000
CREATE_UNICODE_ENVIRONMENT = 0x00000400
STARTF_USESTDHANDLES = 0x00000100
PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE = 0x00020016
INFINITE = 0xFFFFFFFF
WAIT_OBJECT_0 = 0x00000000

MAX_SCROLLBACK_CHARS = 65536


class _COORD(ctypes.Structure):
    _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]


class _SECURITY_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("nLength", wintypes.DWORD),
        ("lpSecurityDescriptor", wintypes.LPVOID),
        ("bInheritHandle", wintypes.BOOL),
    ]


class _STARTUPINFOW(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("lpReserved", wintypes.LPWSTR),
        ("lpDesktop", wintypes.LPWSTR),
        ("lpTitle", wintypes.LPWSTR),
        ("dwX", wintypes.DWORD),
        ("dwY", wintypes.DWORD),
        ("dwXSize", wintypes.DWORD),
        ("dwYSize", wintypes.DWORD),
        ("dwXCountChars", wintypes.DWORD),
        ("dwYCountChars", wintypes.DWORD),
        ("dwFillAttribute", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("wShowWindow", wintypes.WORD),
        ("cbReserved2", wintypes.WORD),
        ("lpReserved2", ctypes.POINTER(ctypes.c_byte)),
        ("hStdInput", wintypes.HANDLE),
        ("hStdOutput", wintypes.HANDLE),
        ("hStdError", wintypes.HANDLE),
    ]


class _STARTUPINFOEXW(ctypes.Structure):
    _fields_ = [
        ("StartupInfo", _STARTUPINFOW),
        ("lpAttributeList", ctypes.c_void_p),
    ]


class _PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("hProcess", wintypes.HANDLE),
        ("hThread", wintypes.HANDLE),
        ("dwProcessId", wintypes.DWORD),
        ("dwThreadId", wintypes.DWORD),
    ]


if os.name == "nt":
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _k32.CreatePipe.argtypes = [
        ctypes.POINTER(wintypes.HANDLE),
        ctypes.POINTER(wintypes.HANDLE),
        ctypes.POINTER(_SECURITY_ATTRIBUTES),
        wintypes.DWORD,
    ]
    _k32.CreatePipe.restype = wintypes.BOOL

    _k32.CreatePseudoConsole.argtypes = [
        _COORD,
        wintypes.HANDLE,
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    _k32.CreatePseudoConsole.restype = ctypes.c_long

    _k32.ResizePseudoConsole.argtypes = [ctypes.c_void_p, _COORD]
    _k32.ResizePseudoConsole.restype = ctypes.c_long

    _k32.ClosePseudoConsole.argtypes = [ctypes.c_void_p]
    _k32.ClosePseudoConsole.restype = None

    _k32.InitializeProcThreadAttributeList.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    _k32.InitializeProcThreadAttributeList.restype = wintypes.BOOL

    _k32.UpdateProcThreadAttribute.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.c_size_t,
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    _k32.UpdateProcThreadAttribute.restype = wintypes.BOOL

    _k32.DeleteProcThreadAttributeList.argtypes = [ctypes.c_void_p]
    _k32.DeleteProcThreadAttributeList.restype = None

    _k32.CreateProcessW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.BOOL,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.LPCWSTR,
        ctypes.POINTER(_STARTUPINFOEXW),
        ctypes.POINTER(_PROCESS_INFORMATION),
    ]
    _k32.CreateProcessW.restype = wintypes.BOOL

    _k32.ReadFile.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.c_void_p,
    ]
    _k32.ReadFile.restype = wintypes.BOOL

    _k32.WriteFile.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.c_void_p,
    ]
    _k32.WriteFile.restype = wintypes.BOOL

    _k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _k32.WaitForSingleObject.restype = wintypes.DWORD

    _k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _k32.GetExitCodeProcess.restype = wintypes.BOOL

    _k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _k32.TerminateProcess.restype = wintypes.BOOL

    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32.CloseHandle.restype = wintypes.BOOL
else:
    _k32 = None


def _clamp_size(cols: int, rows: int) -> tuple[int, int]:
    return max(20, min(400, int(cols or 100))), max(5, min(150, int(rows or 28)))


def resolve_shell_command(preferred: str = "auto") -> tuple[str, list[str], str]:
    """Resolve Windows shell executable, args, and display label."""
    choice = (preferred or "auto").strip().lower()
    if choice in ("auto", "pwsh"):
        pwsh = shutil.which("pwsh")
        if pwsh:
            return pwsh, ["-NoLogo"], "PowerShell 7"
        if choice == "pwsh":
            ps = shutil.which("powershell")
            if ps:
                return ps, ["-NoLogo"], "Windows PowerShell"
    if choice in ("auto", "powershell"):
        ps = shutil.which("powershell")
        if ps:
            return ps, ["-NoLogo"], "Windows PowerShell"
    cmd_exe = os.environ.get("COMSPEC") or shutil.which("cmd.exe") or r"C:\Windows\System32\cmd.exe"
    return cmd_exe, [], "Command Prompt"


def _build_env_block(extra_env: dict[str, str] | None = None) -> ctypes.Array:
    merged = dict(os.environ)
    merged["TERM"] = "xterm-256color"
    merged["COLORTERM"] = "truecolor"
    if extra_env:
        for k, v in extra_env.items():
            if v is None:
                merged.pop(k, None)
            else:
                merged[str(k)] = str(v)
    items = sorted(merged.items(), key=lambda kv: kv[0].upper())
    block_text = "\0".join(f"{k}={v}" for k, v in items) + "\0\0"
    raw = block_text.encode("utf-16-le")
    return ctypes.create_string_buffer(raw, len(raw))


def _close_handle_safe(handle: int | None) -> None:
    if handle and _k32 is not None:
        try:
            _k32.CloseHandle(wintypes.HANDLE(handle))
        except Exception:
            pass


class ConPtySession:
    """Single Windows ConPTY pseudo-console process + SSE fan-out."""

    def __init__(
        self,
        sid: str,
        title: str,
        cmd_line: str,
        cwd: str,
        cols: int = 100,
        rows: int = 28,
        extra_env: dict[str, str] | None = None,
        initial_input: str = "",
    ) -> None:
        if _k32 is None:
            raise RuntimeError("ConPTY terminal is only supported on Windows")

        self.id = sid
        self.title = title
        self.cwd = cwd
        self.cols, self.rows = _clamp_size(cols, rows)
        self.created_at = time.time()
        self.alive = True
        self.exit_code: int | None = None

        self._lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._closed = False
        self._scrollback: deque[str] = deque()
        self._scrollback_chars = 0
        self._subscribers: list[queue.Queue[tuple[str, Any]]] = []

        self._hpc: ctypes.c_void_p | None = None
        self._h_in_write: int | None = None
        self._h_out_read: int | None = None
        self._h_process: int | None = None
        self._h_thread: int | None = None
        self.pid: int = 0

        self._spawn(cmd_line, cwd, extra_env)

        self._reader_thread = threading.Thread(
            target=self._read_loop,
            name=f"conpty-read-{sid}",
            daemon=True,
        )
        self._waiter_thread = threading.Thread(
            target=self._wait_loop,
            name=f"conpty-wait-{sid}",
            daemon=True,
        )
        self._reader_thread.start()
        self._waiter_thread.start()

        if initial_input:
            self.write(initial_input)

    def _spawn(self, cmd_line: str, cwd: str, extra_env: dict[str, str] | None) -> None:
        sa = _SECURITY_ATTRIBUTES()
        sa.nLength = ctypes.sizeof(_SECURITY_ATTRIBUTES)
        sa.lpSecurityDescriptor = None
        sa.bInheritHandle = True

        in_read = wintypes.HANDLE()
        in_write = wintypes.HANDLE()
        out_read = wintypes.HANDLE()
        out_write = wintypes.HANDLE()

        if not _k32.CreatePipe(ctypes.byref(in_read), ctypes.byref(in_write), ctypes.byref(sa), 0):
            raise OSError(ctypes.get_last_error(), "CreatePipe (input) failed")
        if not _k32.CreatePipe(ctypes.byref(out_read), ctypes.byref(out_write), ctypes.byref(sa), 0):
            _close_handle_safe(in_read.value)
            _close_handle_safe(in_write.value)
            raise OSError(ctypes.get_last_error(), "CreatePipe (output) failed")

        hpc = ctypes.c_void_p()
        size = _COORD(self.cols, self.rows)
        hr = _k32.CreatePseudoConsole(size, in_read, out_write, 0, ctypes.byref(hpc))
        if hr != 0:
            for h in (in_read.value, in_write.value, out_read.value, out_write.value):
                _close_handle_safe(h)
            raise OSError(hr, f"CreatePseudoConsole failed with HRESULT 0x{hr & 0xFFFFFFFF:08X}")

        self._hpc = hpc
        self._h_in_write = in_write.value
        self._h_out_read = out_read.value

        attr_size = ctypes.c_size_t(0)
        _k32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(attr_size))
        attr_buf = ctypes.create_string_buffer(attr_size.value)
        attr_ptr = ctypes.cast(attr_buf, ctypes.c_void_p)
        if not _k32.InitializeProcThreadAttributeList(attr_ptr, 1, 0, ctypes.byref(attr_size)):
            err = ctypes.get_last_error()
            _close_handle_safe(in_read.value)
            _close_handle_safe(out_write.value)
            self.close()
            raise OSError(err, "InitializeProcThreadAttributeList failed")

        attr_initialized = True
        try:
            # Critical ConPTY rule: pass the HPCON handle value directly as lpValue (not byref).
            ok = _k32.UpdateProcThreadAttribute(
                attr_ptr,
                0,
                PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE,
                ctypes.c_void_p(hpc.value),
                ctypes.sizeof(ctypes.c_void_p),
                None,
                None,
            )
            if not ok:
                raise OSError(ctypes.get_last_error(), "UpdateProcThreadAttribute failed")

            si = _STARTUPINFOEXW()
            si.StartupInfo.cb = ctypes.sizeof(_STARTUPINFOEXW)
            si.StartupInfo.dwFlags = STARTF_USESTDHANDLES
            si.lpAttributeList = attr_ptr.value

            pi = _PROCESS_INFORMATION()
            cmd_buf = ctypes.create_unicode_buffer(cmd_line)
            env_block = _build_env_block(extra_env)

            created = _k32.CreateProcessW(
                None,
                cmd_buf,
                None,
                None,
                False,
                EXTENDED_STARTUPINFO_PRESENT | CREATE_UNICODE_ENVIRONMENT,
                ctypes.cast(env_block, ctypes.c_void_p),
                cwd,
                ctypes.byref(si),
                ctypes.byref(pi),
            )
            if not created:
                raise OSError(ctypes.get_last_error(), f"CreateProcessW failed for: {cmd_line}")

            self._h_process = pi.hProcess
            self._h_thread = pi.hThread
            self.pid = int(pi.dwProcessId)
            assign_handle_to_job(int(pi.hProcess) if pi.hProcess else None)
        except Exception:
            if attr_initialized:
                _k32.DeleteProcThreadAttributeList(attr_ptr)
            _close_handle_safe(in_read.value)
            _close_handle_safe(out_write.value)
            self.close()
            raise
        finally:
            if attr_initialized and self._h_process:
                _k32.DeleteProcThreadAttributeList(attr_ptr)

        # Close ConPTY-side pipe ends in parent so EOF triggers when child exits.
        _close_handle_safe(in_read.value)
        _close_handle_safe(out_write.value)

    def _append_scrollback(self, text: str) -> None:
        if not text:
            return
        with self._lock:
            self._scrollback.append(text)
            self._scrollback_chars += len(text)
            while self._scrollback_chars > MAX_SCROLLBACK_CHARS and self._scrollback:
                dropped = self._scrollback.popleft()
                self._scrollback_chars -= len(dropped)
            subs = list(self._subscribers)
        for q in subs:
            try:
                q.put_nowait(("data", text))
            except queue.Full:
                pass

    def _broadcast_exit(self, code: int) -> None:
        with self._lock:
            self.alive = False
            self.exit_code = code
            subs = list(self._subscribers)
        for q in subs:
            try:
                q.put_nowait(("exit", code))
            except queue.Full:
                pass

    def _read_loop(self) -> None:
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        buf = ctypes.create_string_buffer(4096)
        read_bytes = wintypes.DWORD(0)
        while True:
            handle = self._h_out_read
            if not handle or self._closed:
                break
            ok = _k32.ReadFile(wintypes.HANDLE(handle), buf, 4096, ctypes.byref(read_bytes), None)
            if not ok or read_bytes.value == 0:
                break
            chunk = decoder.decode(buf.raw[: read_bytes.value], False)
            if chunk:
                self._append_scrollback(chunk)
        tail = decoder.decode(b"", True)
        if tail:
            self._append_scrollback(tail)

    def _wait_loop(self) -> None:
        h_proc = self._h_process
        if not h_proc:
            return
        _k32.WaitForSingleObject(wintypes.HANDLE(h_proc), INFINITE)
        code = wintypes.DWORD(0)
        _k32.GetExitCodeProcess(wintypes.HANDLE(h_proc), ctypes.byref(code))
        self._broadcast_exit(int(code.value))

    def subscribe(self) -> tuple[str, queue.Queue[tuple[str, Any]], bool, int | None]:
        q: queue.Queue[tuple[str, Any]] = queue.Queue(maxsize=400)
        with self._lock:
            snapshot = "".join(self._scrollback)
            alive = self.alive
            exit_code = self.exit_code
            self._subscribers.append(q)
        return snapshot, q, alive, exit_code

    def unsubscribe(self, q: queue.Queue[tuple[str, Any]]) -> None:
        with self._lock:
            if q in self._subscribers:
                self._subscribers.remove(q)

    def write(self, data: str) -> None:
        if not data or self._closed or not self.alive:
            return
        raw = data.encode("utf-8")
        with self._write_lock:
            handle = self._h_in_write
            if not handle or self._closed:
                return
            written = wintypes.DWORD(0)
            ptr = 0
            while ptr < len(raw):
                chunk = raw[ptr : ptr + 4096]
                buf = ctypes.create_string_buffer(chunk, len(chunk))
                ok = _k32.WriteFile(wintypes.HANDLE(handle), buf, len(chunk), ctypes.byref(written), None)
                if not ok:
                    break
                ptr += max(1, written.value)

    def resize(self, cols: int, rows: int) -> tuple[int, int]:
        c, r = _clamp_size(cols, rows)
        with self._lock:
            self.cols, self.rows = c, r
            hpc = self._hpc
            closed = self._closed
        if hpc is not None and not closed:
            _k32.ResizePseudoConsole(hpc, _COORD(c, r))
        return c, r

    def summary(self) -> dict:
        with self._lock:
            return {
                "id": self.id,
                "title": self.title,
                "cwd": self.cwd,
                "cols": self.cols,
                "rows": self.rows,
                "pid": self.pid,
                "alive": self.alive,
                "exit_code": self.exit_code,
            }

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self.alive = False
            hpc = self._hpc
            self._hpc = None
            h_proc = self._h_process
            self._h_process = None
            h_thread = self._h_thread
            self._h_thread = None
            h_in = self._h_in_write
            self._h_in_write = None
            h_out = self._h_out_read
            self._h_out_read = None
            subs = list(self._subscribers)

        if h_proc:
            code = wintypes.DWORD(0)
            if _k32.WaitForSingleObject(wintypes.HANDLE(h_proc), 0) != WAIT_OBJECT_0:
                _k32.TerminateProcess(wintypes.HANDLE(h_proc), 0)
            _k32.GetExitCodeProcess(wintypes.HANDLE(h_proc), ctypes.byref(code))
            self.exit_code = int(code.value)

        if hpc is not None:
            try:
                _k32.ClosePseudoConsole(hpc)
            except Exception:
                pass

        for handle in (h_in, h_out, h_thread, h_proc):
            _close_handle_safe(handle)

        for q in subs:
            try:
                q.put_nowait(("exit", self.exit_code if self.exit_code is not None else 0))
            except queue.Full:
                pass


class TerminalManager:
    """Tracks multiple live ConPTY terminal sessions for Rebuttal Sidecar."""

    def __init__(self, env_provider=None) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, ConPtySession] = {}
        self._env_provider = env_provider

    def list_sessions(self) -> list[dict]:
        with self._lock:
            sessions = list(self._sessions.values())
        return [s.summary() for s in sessions]

    def get_session(self, sid: str) -> ConPtySession:
        with self._lock:
            sess = self._sessions.get(sid)
        if sess is None:
            raise KeyError(f"Terminal session not found: {sid}")
        return sess

    def create_session(
        self,
        cwd: str = "",
        shell: str = "auto",
        command: str = "",
        title: str = "",
        cols: int = 100,
        rows: int = 28,
    ) -> dict:
        target_cwd = Path(cwd).expanduser().resolve() if cwd else Path.home()
        if not target_cwd.is_dir():
            target_cwd = Path.home()

        exe, shell_args, shell_label = resolve_shell_command(shell)
        quoted_parts = [f'"{exe}"' if " " in exe else exe, *shell_args]
        cmd_line = " ".join(quoted_parts)

        sid = f"term-{uuid.uuid4().hex[:8]}"
        session_title = title.strip() or shell_label
        extra_env = self._env_provider() if callable(self._env_provider) else {}
        initial_input = f"{command.strip()}\r" if command.strip() else ""

        sess = ConPtySession(
            sid=sid,
            title=session_title,
            cmd_line=cmd_line,
            cwd=str(target_cwd),
            cols=cols,
            rows=rows,
            extra_env=extra_env,
            initial_input=initial_input,
        )
        with self._lock:
            self._sessions[sid] = sess
        return sess.summary()

    def write_input(self, sid: str, data: str) -> None:
        self.get_session(sid).write(data)

    def resize_session(self, sid: str, cols: int, rows: int) -> dict:
        sess = self.get_session(sid)
        c, r = sess.resize(cols, rows)
        return {"id": sid, "cols": c, "rows": r}

    def close_session(self, sid: str) -> None:
        with self._lock:
            sess = self._sessions.pop(sid, None)
        if sess is None:
            raise KeyError(f"Terminal session not found: {sid}")
        sess.close()

    def close_all(self) -> None:
        with self._lock:
            sessions = list(self._sessions.values())
            self._sessions.clear()
        for sess in sessions:
            sess.close()
