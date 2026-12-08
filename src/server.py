"""Multi-threaded local Bottle HTTP API and SSE event broker."""

from __future__ import annotations

import gc
import hmac
import json
import mimetypes
import os
import queue
import secrets
import shutil
import socketserver
import subprocess
import threading
import time
import wsgiref.simple_server
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from bottle import Bottle, HTTPResponse, request, response

from bilingual_manager import export_bilingual_markdown, load_bilingual_state, save_bilingual_translations
from companion_templates import COMPANION_TEMPLATES, create_companion_file, read_companion_content
from paper_insights import analyze_paper_insights, save_insight_override
from config import (
    APP_VERSION,
    AppConfig,
    get_windows_autostart_enabled,
    set_windows_autostart,
)
from updater import UpdateManager
from demo_workspace import ensure_demo_workspace
from diff_engine import (
    CompileCoordinator,
    CompileError,
    annotate_diff_tex_with_tags,
    build_annotated_diff_pdf,
    extract_diff_hunks,
    get_manuscript_diff_tex_path,
)
from docx_engine import export_markdown_to_docx
from mcp_server import (
    McpServer,
    build_connection_info,
    clear_runtime_info,
    default_runtime_path,
    write_runtime_info,
)
from patent_manager import IMAGE_SUFFIXES, PatentManager, ensure_demo_patent
from patent_timeline import (
    collect_all_patent_alerts,
    get_windows_reminder_task_status,
    list_patent_reminder_overview,
    run_reminder_check,
    send_smtp_reminder,
    set_windows_reminder_task,
)
from patent_vcs import (
    create_snapshot,
    invalidate_patent_vcs_cache,
    list_snapshots,
)
from proc_utils import check_toolchain, scan_local_tex_installations
from scanner import (
    WorkspacePaths,
    clear_git_caches,
    list_baselines,
    read_research_doc,
    resolve_workspace,
    save_research_doc,
    scan_research_docs,
    scan_workspace,
    verify_git_baseline_ref,
)
from skills_manager import get_skill_install_status, install_skills_to_target
from terminal_manager import TerminalManager
from tex_installer import CTAN_MIRRORS, TexInstallerManager
from todo_manager import VALID_ENGINES, TodoManager, compute_rebuttal_linkage
from watcher import ManuscriptWatcher, PatentWatcher

MIME_OVERRIDES = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".wasm": "application/wasm",
    ".pdf": "application/pdf",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".ttf": "font/ttf",
}


class ThreadingWSGIServer(socketserver.ThreadingMixIn, wsgiref.simple_server.WSGIServer):
    daemon_threads = True
    allow_reuse_address = True


class QuietWSGIHandler(wsgiref.simple_server.WSGIRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return


class SSEBroker:
    """Thread-safe Server-Sent Events pub/sub broker."""

    def __init__(self, on_count_change: Callable[[int], None] | None = None) -> None:
        self._lock = threading.Lock()
        self._clients: list[queue.Queue] = []
        self._on_count_change = on_count_change

    def client_count(self) -> int:
        with self._lock:
            return len(self._clients)

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=100)
        with self._lock:
            self._clients.append(q)
            count = len(self._clients)
        if self._on_count_change:
            try:
                self._on_count_change(count)
            except Exception:
                pass
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._clients:
                self._clients.remove(q)
            count = len(self._clients)
        if self._on_count_change:
            try:
                self._on_count_change(count)
            except Exception:
                pass

    def publish(self, event: str, data: dict) -> None:
        payload = f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
        with self._lock:
            clients = list(self._clients)
        for q in clients:
            try:
                q.put_nowait(payload)
            except queue.Full:
                pass


def _json_response(payload: dict, status: int = 200) -> HTTPResponse:
    return HTTPResponse(
        body=json.dumps(payload, ensure_ascii=False),
        status=status,
        headers={"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"},
    )


def _qstr(key: str, default: str = "") -> str:
    """Decode UTF-8 query parameter reliably under Bottle WSGI latin-1 defaults."""
    val = request.query.getunicode(key)
    return val.strip() if val is not None else default


def _utf8_route_param(raw: str) -> str:
    try:
        return raw.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return raw


class SidecarApp:
    """Coordinates workspace state, Todo CRUD, compiler queue, watcher, and HTTP server."""

    def __init__(
        self,
        config: AppConfig | None = None,
        web_dir: Path | None = None,
        initial_workspace: str = "",
        folder_dialog_fn: Callable[[], str | None] | None = None,
        enable_watchers: bool = True,
    ) -> None:
        self.config = config or AppConfig()
        self.web_dir = web_dir or (Path(__file__).resolve().parent.parent / "web")
        self.folder_dialog_fn = folder_dialog_fn
        self.file_dialog_fn: Callable[[], str | None] | None = None
        self.save_dialog_fn: Callable[..., str | None] | None = None
        self.focus_window_fn: Callable[[], bool | None] | None = None
        self.request_exit_fn: Callable[[], None] | None = None
        self.desktop_name: str = ""
        self._enable_watchers = bool(enable_watchers)

        self._idle_lock = threading.Lock()
        self._ui_visible: bool = True
        self._idle_hibernated: bool = False
        self._idle_timer: threading.Timer | None = None
        self._last_activity_ts: float = time.monotonic()

        self.broker = SSEBroker(on_count_change=self._on_sse_client_count_changed)
        self.todo_mgr = TodoManager()
        self.patent_mgr = PatentManager()
        self._diff_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="diff-worker")
        self.coordinator = CompileCoordinator(on_event=self._on_compile_event)
        self.updater = UpdateManager(on_event=lambda st: self.broker.publish("UPDATE_STATUS", st))
        self.tex_installer = TexInstallerManager(
            on_event=self._on_compile_event,
            on_bin_detected=self._on_tex_bin_detected,
        )
        self.watcher = ManuscriptWatcher(
            on_auto_compile=self._on_watcher_auto_compile,
            on_source_dirty=self._on_watcher_dirty,
            on_todo_changed=self._on_watcher_todo,
            was_self_todo_write=self.todo_mgr.was_written_recently,
            on_research_docs_changed=self._on_research_docs_changed,
        )
        self.patent_watcher = PatentWatcher(
            on_file_changed=self._on_patent_file_changed,
            on_data_changed=self._on_patent_data_changed,
            was_self_write=self.patent_mgr.was_written_recently,
        )

        self._state_lock = threading.Lock()
        self.workspace: WorkspacePaths | None = None
        self.workspace_info: dict = self._empty_workspace_info()
        self.active_manuscript: str = ""
        self.active_patent_dir: str = ""
        self.on_modules_changed: Callable[[dict], None] | None = None

        self._term_token: str = secrets.token_urlsafe(24)
        self.mcp_server = McpServer(self)
        self.terminal_mgr = TerminalManager(env_provider=self._terminal_env)

        self._httpd: ThreadingWSGIServer | None = None
        self._server_thread: threading.Thread | None = None
        self.port: int = 0

        self.bottle = Bottle()
        self._register_routes()

        if initial_workspace and Path(initial_workspace).is_dir() and not self.is_module_enabled("paper") and self.is_module_enabled("patent"):
            try:
                self.open_patent(initial_workspace, emit_event=False)
            except OSError:
                pass
        else:
            startup_ws = initial_workspace or self.config.last_workspace
            if self.is_module_enabled("paper") and startup_ws and Path(startup_ws).is_dir():
                try:
                    self.open_workspace(startup_ws, emit_event=False)
                except OSError:
                    pass

            if self.is_module_enabled("patent") and self.config.last_patent and Path(self.config.last_patent).is_dir():
                try:
                    self.open_patent(self.config.last_patent, emit_event=False)
                except OSError:
                    pass

    def is_module_installed(self, name: str) -> bool:
        return self.config.is_module_installed(name)

    def is_module_enabled(self, name: str) -> bool:
        return self.config.is_module_enabled(name)

    def get_features_payload(self) -> dict:
        return self.config.get_features_payload()

    def _module_disabled_response(self, mod: str) -> HTTPResponse:
        label = "论文返修管理" if mod == "paper" else "专利管理"
        return _json_response({"error": f"{label}模块未启用或未安装"}, status=403)

    def _on_sse_client_count_changed(self, count: int) -> None:
        if count > 0:
            self.wake_from_idle()
        elif count == 0:
            self._schedule_idle_hibernation(delay_sec=15.0)

    def _schedule_idle_hibernation(self, delay_sec: float = 15.0) -> None:
        with self._idle_lock:
            if self._idle_timer is not None:
                self._idle_timer.cancel()
            t = threading.Timer(max(0.5, float(delay_sec)), self.enter_idle_hibernation)
            t.daemon = True
            t.start()
            self._idle_timer = t

    def enter_idle_hibernation(self) -> dict:
        """Release parsed AST/VCS/Git caches when no active frontend page needs them."""
        with self._idle_lock:
            if self._idle_timer is not None:
                self._idle_timer.cancel()
                self._idle_timer = None
            self._idle_hibernated = True
        self.patent_mgr.clear_caches()
        invalidate_patent_vcs_cache()
        clear_git_caches()
        gc.collect()
        return {
            "hibernated": True,
            "sse_clients": self.broker.client_count(),
            "visible": self._ui_visible,
        }

    def wake_from_idle(self) -> None:
        with self._idle_lock:
            if self._idle_timer is not None:
                self._idle_timer.cancel()
                self._idle_timer = None
            self._last_activity_ts = time.monotonic()
            self._idle_hibernated = False

    def _empty_workspace_info(self) -> dict:
        return {
            "project_root": "",
            "manuscripts_dir": "",
            "git_root": "",
            "manuscripts": [],
            "archive_baselines": [],
            "research_docs": [],
        }

    def _on_compile_event(self, event: str, payload: dict) -> None:
        self.broker.publish(event, payload)

    def _on_tex_bin_detected(self, bin_dir: str) -> None:
        if not bin_dir or self.config.compiler.get("tex_bin_dir"):
            return
        updated = self.config.update_compiler({"tex_bin_dir": bin_dir})
        self.broker.publish("SETTINGS_UPDATED", {"compiler": updated})

    def _on_watcher_dirty(self, manuscript: str, filename: str) -> None:
        self.coordinator.mark_dirty(manuscript, filename)
        self.broker.publish("FILES_CHANGED", {"manuscript": manuscript, "file": filename})

    def _on_watcher_auto_compile(self, manuscript: str) -> None:
        self.trigger_compile(manuscript)

    def _on_watcher_todo(self, manuscript: str) -> None:
        with self._state_lock:
            ws = self.workspace
        if not ws:
            return
        doc = self.todo_mgr.load(ws.manuscripts_dir / manuscript)
        self.broker.publish("TODO_UPDATED", doc)

    def _on_research_docs_changed(self, filename: str) -> None:
        with self._state_lock:
            ws = self.workspace
        if not ws:
            return
        docs_meta = scan_research_docs(ws.project_root)
        with self._state_lock:
            if self.workspace and self.workspace.project_root == ws.project_root:
                self.workspace_info["research_docs"] = docs_meta
        self.broker.publish("RESEARCH_DOCS_UPDATED", {"filename": filename, "research_docs": docs_meta})

    def get_paper_insights_report(self, manuscript: str = "") -> dict:
        name = (manuscript or self.active_manuscript or "").strip()
        mdir = self._manuscript_dir(name)
        with self._state_lock:
            ws = self.workspace
        if not ws:
            raise ValueError("No workspace opened")
        todo_doc = self.todo_mgr.load(mdir)
        status = self.coordinator.get_status(name, ws=ws)
        diff_tex = get_manuscript_diff_tex_path(ws, name)
        baselines = list_baselines(ws, name, include_all_commits=False)
        return analyze_paper_insights(
            ws=ws,
            manuscript_name=name,
            todo_doc=todo_doc,
            compile_status=status,
            diff_tex_path=diff_tex,
            baselines=baselines,
        )

    def resolve_insight_finding(
        self,
        finding_id: str,
        action: str = "dismiss",
        reason: str = "",
        manuscript: str = "",
    ) -> dict:
        name = (manuscript or self.active_manuscript or "").strip()
        mdir = self._manuscript_dir(name)
        save_insight_override(mdir, finding_id=finding_id, action=action, reason=reason, resolved_by="ai")
        report = self.get_paper_insights_report(name)
        return {"manuscript": name, "ai_audit": report["ai_audit"]}

    def _on_patent_file_changed(self, filename: str) -> None:
        self.broker.publish("PATENT_FILES_CHANGED", {"file": filename})

    def _on_patent_data_changed(self, filename: str) -> None:
        if not self.active_patent_dir:
            return
        self.broker.publish("PATENT_UPDATED", self.get_patent_state_payload())

    def _active_patent_path(self) -> Path:
        with self._state_lock:
            p = self.active_patent_dir
        if not p or not Path(p).is_dir():
            raise ValueError("请先新建或打开一个专利项目")
        return Path(p).resolve()

    def _reminders_view(self) -> dict:
        rem = self.config.reminders
        rem["task_supported"] = hasattr(self, "folder_dialog_fn") or True
        try:
            rem["task_registered"] = get_windows_reminder_task_status()
        except OSError:
            rem["task_registered"] = False
        return rem

    def get_patent_state_payload(self) -> dict:
        with self._state_lock:
            pdir = self.active_patent_dir
        if pdir and Path(pdir).is_dir():
            core = self.patent_mgr.get_patent_payload(
                Path(pdir),
                advance_days=int(self.config.reminders.get("advance_days", 30)),
            )
        else:
            core = {
                "patent_dir": "",
                "meta": {},
                "feedback": {"patent": "", "raw_batches": [], "items": []},
                "documents": [],
                "figures": [],
                "headings": [],
                "schedule": {"active_alerts": [], "fee_schedule": []},
                "snapshots": [],
                "numeral_check": {"items": [], "undeclared": [], "missing_count": 0},
            }
        return {
            **core,
            "patent_history": self.config.patent_history,
            "reminders": self._reminders_view(),
            "alerts": collect_all_patent_alerts(self.config) if self.is_module_enabled("patent") else [],
        }

    def open_patent(
        self,
        path_str: str,
        emit_event: bool = True,
        title: str = "",
        patent_type: str = "invention",
    ) -> dict:
        payload = self.patent_mgr.init_or_scan_patent(
            path_str,
            title=title,
            patent_type=patent_type,
            advance_days=int(self.config.reminders.get("advance_days", 30)),
        )
        pdir = payload["patent_dir"]
        with self._state_lock:
            self.active_patent_dir = pdir

        meta = payload["meta"]
        self.config.record_patent(
            pdir,
            name=str(meta.get("title") or Path(pdir).name),
            patent_type=str(meta.get("patent_type") or "invention"),
            stage=str(meta.get("stage") or "drafting"),
        )
        if self._enable_watchers and self.is_module_enabled("patent"):
            self.patent_watcher.configure(Path(pdir))
        full = self.get_patent_state_payload()
        if emit_event:
            self.broker.publish("PATENT_UPDATED", full)
        return full

    def _load_manuscript_hunks(self, manuscript_name: str) -> tuple[Path, Path | None, list[dict]]:
        mdir = self._manuscript_dir(manuscript_name)
        with self._state_lock:
            ws = self.workspace
        diff_tex = get_manuscript_diff_tex_path(ws, manuscript_name) if ws else None
        hunks = extract_diff_hunks(diff_tex) if diff_tex else []
        return mdir, diff_tex, hunks

    def _manuscript_dir(self, name: str) -> Path:
        with self._state_lock:
            ws = self.workspace
        if not ws:
            raise ValueError("No workspace opened")
        if not name or "/" in name or "\\" in name or ".." in name:
            raise ValueError(f"Invalid manuscript name: {name}")
        target = (ws.manuscripts_dir / name).resolve()
        if not target.is_dir() or target.parent != ws.manuscripts_dir.resolve():
            raise FileNotFoundError(f"Manuscript not found: {name}")
        return target

    def open_workspace(self, path_str: str, emit_event: bool = True, custom_name: str = "") -> dict:
        info = scan_workspace(path_str)
        ws = resolve_workspace(path_str)
        manuscripts = info["manuscripts"]
        remembered = self.config.get_last_manuscript(info["project_root"])
        names = [m["name"] for m in manuscripts]
        active = remembered if remembered in names else (names[0] if names else "")

        with self._state_lock:
            self.workspace = ws
            self.workspace_info = info
            self.active_manuscript = active

        self.config.record_workspace(
            info["project_root"],
            manuscript_count=len(manuscripts),
            active_manuscript=active,
            custom_name=custom_name,
        )
        compiler = self.config.compiler
        if self._enable_watchers and self.is_module_enabled("paper"):
            self.watcher.configure(
                manuscripts_dir=ws.manuscripts_dir,
                active_manuscript=active,
                auto_compile=compiler["auto_compile"],
                debounce_ms=compiler["debounce_ms"],
                docs_dir=ws.project_root / "docs",
            )

        payload = self.get_workspace_payload()
        if emit_event:
            self.broker.publish("WORKSPACE_UPDATED", payload)
        return payload

    def get_workspace_payload(self) -> dict:
        with self._state_lock:
            info = dict(self.workspace_info)
            active = self.active_manuscript
        return {
            **info,
            "active_manuscript": active,
            "recent_workspaces": self.config.recent_workspaces,
            "workspace_history": self.config.workspace_history,
        }

    def trigger_compile(
        self,
        manuscript_name: str,
        baseline: dict | None = ...,
        engine: str | None = None,
        target_tex: str = "",
    ) -> dict:
        manuscript_dir = self._manuscript_dir(manuscript_name)
        todo_doc = self.todo_mgr.load(manuscript_dir)
        resolved_baseline = todo_doc["active_baseline"] if baseline is ... else baseline
        explicit_engine = engine.strip() if isinstance(engine, str) else ""
        if explicit_engine in VALID_ENGINES and explicit_engine != todo_doc["engine"]:
            todo_doc = self.todo_mgr.set_preferences(manuscript_dir, engine=explicit_engine)
            self.broker.publish("TODO_UPDATED", todo_doc)
        resolved_engine = explicit_engine if explicit_engine in VALID_ENGINES else todo_doc["engine"]
        with self._state_lock:
            ws = self.workspace
        if not ws:
            raise ValueError("No workspace opened")

        return self.coordinator.enqueue(
            ws=ws,
            manuscript_name=manuscript_name,
            baseline=resolved_baseline,
            preferred_engine=resolved_engine,
            compiler_settings=self.config.compiler,
            target_tex=target_tex,
        )

    def _register_routes(self) -> None:
        app = self.bottle

        @app.get("/")
        def index():
            return self._serve_static("index.html")

        @app.get("/api/workspace")
        def get_workspace():
            return _json_response(self.get_workspace_payload())

        @app.post("/api/workspace/open")
        def post_workspace_open():
            if not self.is_module_enabled("paper"):
                return self._module_disabled_response("paper")
            body = request.json or {}
            path_str = str(body.get("path", "")).strip()
            custom_name = str(body.get("name", "")).strip()
            if not path_str:
                return _json_response({"error": "Missing workspace path"}, status=400)
            try:
                return _json_response(self.open_workspace(path_str, custom_name=custom_name))
            except FileNotFoundError as exc:
                return _json_response({"error": str(exc)}, status=404)

        @app.post("/api/workspace/pick-path")
        def post_workspace_pick_path():
            if not self.folder_dialog_fn:
                return _json_response({"error": "Native folder dialog unavailable in headless mode"}, status=400)
            try:
                selected = self.folder_dialog_fn()
            except Exception as exc:
                return _json_response({"error": str(exc)}, status=500)
            if not selected:
                return _json_response({"cancelled": True})
            info = scan_workspace(selected)
            return _json_response(
                {
                    "cancelled": False,
                    "path": info["project_root"],
                    "suggested_name": Path(info["project_root"]).name or info["project_root"],
                    "manuscript_count": len(info["manuscripts"]),
                }
            )

        @app.post("/api/workspace/select")
        def post_workspace_select():
            if not self.folder_dialog_fn:
                return _json_response({"error": "Native folder dialog unavailable in headless mode"}, status=400)
            try:
                selected = self.folder_dialog_fn()
            except Exception as exc:
                return _json_response({"error": str(exc)}, status=500)
            if not selected:
                return _json_response({"cancelled": True, **self.get_workspace_payload()})
            return _json_response(self.open_workspace(selected))

        @app.post("/api/workspace/demo")
        def post_workspace_demo():
            if not self.is_module_enabled("paper"):
                return self._module_disabled_response("paper")
            demo_root = ensure_demo_workspace()
            return _json_response(self.open_workspace(str(demo_root)))

        @app.patch("/api/workspace/history")
        def patch_workspace_history():
            body = request.json or {}
            path_str = str(body.get("path", "")).strip()
            if not path_str:
                return _json_response({"error": "Missing workspace path"}, status=400)
            if "name" in body:
                self.config.rename_workspace(path_str, str(body["name"]))
            if "pinned" in body:
                self.config.set_workspace_pinned(path_str, bool(body["pinned"]))
            return _json_response({"workspace_history": self.config.workspace_history})

        @app.delete("/api/workspace/history")
        def delete_workspace_history():
            body = request.json or {}
            path_str = str(body.get("path", "")).strip()
            if not path_str:
                return _json_response({"error": "Missing workspace path"}, status=400)
            history = self.config.remove_workspace(path_str)
            return _json_response({"workspace_history": history})

        @app.get("/api/research-docs")
        def get_research_docs():
            if not self.is_module_enabled("paper"):
                return self._module_disabled_response("paper")
            with self._state_lock:
                ws = self.workspace
            if not ws:
                return _json_response({"error": "No workspace opened"}, status=400)
            doc_key = _qstr("key")
            if doc_key:
                try:
                    return _json_response(read_research_doc(ws.project_root, doc_key))
                except ValueError as exc:
                    return _json_response({"error": str(exc)}, status=400)
            return _json_response(
                {
                    "project_root": str(ws.project_root),
                    "docs": scan_research_docs(ws.project_root),
                    "research_docs": scan_research_docs(ws.project_root),
                }
            )

        @app.put("/api/research-docs")
        def put_research_doc():
            if not self.is_module_enabled("paper"):
                return self._module_disabled_response("paper")
            with self._state_lock:
                ws = self.workspace
            if not ws:
                return _json_response({"error": "No workspace opened"}, status=400)
            body = request.json or {}
            doc_key = str(body.get("key", "")).strip()
            init_tpl = bool(body.get("init_template", False))
            raw_content = body.get("content") if "content" in body else None
            try:
                doc = save_research_doc(
                    ws.project_root,
                    doc_key,
                    content=str(raw_content) if raw_content is not None else None,
                    init_template=init_tpl,
                )
            except (ValueError, OSError) as exc:
                return _json_response({"error": str(exc)}, status=400)
            docs_meta = scan_research_docs(ws.project_root)
            with self._state_lock:
                self.workspace_info["research_docs"] = docs_meta
            self.broker.publish("WORKSPACE_UPDATED", self.get_workspace_payload())
            return _json_response({"doc": doc, "research_docs": docs_meta})

        @app.get("/api/baselines")
        def get_baselines():
            name = _qstr("manuscript")
            all_commits = _qstr("all_commits", "0").lower() in ("1", "true", "yes")
            try:
                self._manuscript_dir(name)
            except (ValueError, FileNotFoundError) as exc:
                return _json_response({"error": str(exc)}, status=400)
            with self._state_lock:
                ws = self.workspace
            return _json_response(list_baselines(ws, name, include_all_commits=all_commits))

        @app.get("/api/baselines/verify")
        def get_baselines_verify():
            name = _qstr("manuscript")
            ref = _qstr("ref")
            try:
                self._manuscript_dir(name)
                with self._state_lock:
                    ws = self.workspace
                item = verify_git_baseline_ref(ws, name, ref)
                return _json_response({"baseline": item})
            except (ValueError, FileNotFoundError) as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.get("/api/todos")
        def get_todos():
            name = _qstr("manuscript")
            try:
                mdir = self._manuscript_dir(name)
            except (ValueError, FileNotFoundError) as exc:
                return _json_response({"error": str(exc)}, status=400)
            with self._state_lock:
                self.active_manuscript = name
                root_path = self.workspace_info.get("project_root", "")
            if root_path:
                self.config.set_last_manuscript(root_path, name)
            if self._enable_watchers:
                self.watcher.set_active_manuscript(name)
            return _json_response(self.todo_mgr.load(mdir))

        @app.post("/api/todos")
        def post_todos():
            name = _qstr("manuscript")
            body = request.json or {}
            try:
                mdir = self._manuscript_dir(name)
                if "items" in body and isinstance(body["items"], list):
                    doc = self.todo_mgr.save(mdir, body)
                else:
                    doc = self.todo_mgr.add_item(mdir, body)
            except (ValueError, FileNotFoundError) as exc:
                return _json_response({"error": str(exc)}, status=400)
            self.broker.publish("TODO_UPDATED", doc)
            return _json_response(doc)

        @app.patch("/api/todos/<item_id>")
        def patch_todo(item_id: str):
            name = _qstr("manuscript")
            body = request.json or {}
            try:
                mdir = self._manuscript_dir(name)
                doc = self.todo_mgr.update_item(mdir, item_id, body)
            except KeyError as exc:
                return _json_response({"error": str(exc)}, status=404)
            except (ValueError, FileNotFoundError) as exc:
                return _json_response({"error": str(exc)}, status=400)
            self.broker.publish("TODO_UPDATED", doc)
            return _json_response(doc)

        @app.delete("/api/todos/<item_id>")
        def delete_todo(item_id: str):
            name = _qstr("manuscript")
            try:
                mdir = self._manuscript_dir(name)
                doc = self.todo_mgr.delete_item(mdir, item_id)
            except KeyError as exc:
                return _json_response({"error": str(exc)}, status=404)
            except (ValueError, FileNotFoundError) as exc:
                return _json_response({"error": str(exc)}, status=400)
            self.broker.publish("TODO_UPDATED", doc)
            return _json_response(doc)

        @app.get("/api/todos/export")
        def export_todos():
            name = _qstr("manuscript")
            fmt = _qstr("format", "md").lower()
            fmt = fmt if fmt in ("md", "tex") else "md"
            include_refs = _qstr("include_diff_refs").lower() in ("1", "true", "yes")
            raw_pm = _qstr("page_map")
            page_map = None
            if raw_pm:
                try:
                    parsed = json.loads(raw_pm)
                    if isinstance(parsed, dict):
                        page_map = {str(k): int(v) for k, v in parsed.items() if str(v).isdigit()}
                except (ValueError, TypeError):
                    page_map = None
            try:
                mdir, _diff_tex, hunks = self._load_manuscript_hunks(name)
            except (ValueError, FileNotFoundError) as exc:
                return _json_response({"error": str(exc)}, status=400)
            content = self.todo_mgr.export_response_letter(
                mdir,
                fmt=fmt,
                hunks=hunks,
                page_map=page_map,
                include_diff_refs=include_refs,
            )
            return _json_response({"manuscript": name, "format": fmt, "content": content})

        @app.post("/api/todos/export/save")
        def post_save_todos_export():
            if not self.is_module_enabled("paper"):
                return self._module_disabled_response("paper")
            body = request.json or {}
            name = str(body.get("manuscript") or self.active_manuscript).strip()
            fmt = str(body.get("format") or "md").strip().lower()
            fmt = fmt if fmt in ("md", "tex") else "md"
            include_refs = bool(body.get("include_diff_refs", False))
            raw_pm = body.get("page_map")
            page_map = (
                {str(k): int(v) for k, v in raw_pm.items() if isinstance(v, int)}
                if isinstance(raw_pm, dict)
                else None
            )
            try:
                mdir, _diff_tex, hunks = self._load_manuscript_hunks(name)
                content = self.todo_mgr.export_response_letter(
                    mdir,
                    fmt=fmt,
                    hunks=hunks,
                    page_map=page_map,
                    include_diff_refs=include_refs,
                )
                default_name = f"response_letter_{name}.{fmt}"
                ft = ("LaTeX 文件 (*.tex)", "所有文件 (*.*)") if fmt == "tex" else ("Markdown 文件 (*.md)", "所有文件 (*.*)")
                out_path = self._resolve_export_target(
                    body=body,
                    default_dir=mdir,
                    default_filename=default_name,
                    required_ext=f".{fmt}",
                    file_types=ft,
                )
                if out_path is None:
                    return _json_response({"cancelled": True})
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(content, encoding="utf-8")
                return _json_response({"cancelled": False, "exported_path": str(out_path)})
            except (ValueError, FileNotFoundError, OSError) as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.put("/api/baseline")
        def put_baseline():
            name = _qstr("manuscript")
            body = request.json or {}
            try:
                mdir = self._manuscript_dir(name)
                baseline = body["active_baseline"] if "active_baseline" in body else ...
                engine = body.get("engine")
                doc = self.todo_mgr.set_preferences(mdir, active_baseline=baseline, engine=engine)
            except (ValueError, FileNotFoundError) as exc:
                return _json_response({"error": str(exc)}, status=400)

            self.broker.publish("TODO_UPDATED", doc)
            if body.get("compile_now") is True or self.config.compiler["auto_compile"]:
                self.trigger_compile(name)
            return _json_response(doc)

        @app.get("/api/settings")
        def get_settings():
            return _json_response(
                {
                    "app_version": APP_VERSION,
                    "compiler": self.config.compiler,
                    "desktop_shell": bool(self.folder_dialog_fn),
                    "active_workbench": self.config.active_workbench,
                    "close_action": self.config.close_action,
                    "auto_check_update": self.config.auto_check_update,
                    "auto_start": get_windows_autostart_enabled() if os.name == "nt" else self.config.auto_start,
                    "auto_start_supported": os.name == "nt",
                    "updater": self.updater.get_status(),
                    "features": self.get_features_payload(),
                    "patent_alerts": collect_all_patent_alerts(self.config) if self.is_module_enabled("patent") else [],
                }
            )

        @app.put("/api/settings/modules")
        def put_settings_modules():
            body = request.json or {}
            try:
                features = self.config.set_module_prefs(body)
            except ValueError as exc:
                return _json_response({"error": str(exc)}, status=400)

            enabled = features["enabled"]
            if not enabled["paper"]:
                self.watcher.configure(None, "", False, self.config.compiler["debounce_ms"])
                self.watcher.stop()
            elif self._enable_watchers:
                with self._state_lock:
                    ws = self.workspace
                    active_ms = self.active_manuscript
                if ws is None and self.config.last_workspace and Path(self.config.last_workspace).is_dir():
                    try:
                        self.open_workspace(self.config.last_workspace, emit_event=False)
                    except OSError:
                        pass
                elif ws is not None:
                    comp = self.config.compiler
                    self.watcher.configure(
                        manuscripts_dir=ws.manuscripts_dir,
                        active_manuscript=active_ms,
                        auto_compile=comp["auto_compile"],
                        debounce_ms=comp["debounce_ms"],
                        docs_dir=ws.project_root / "docs",
                    )

            if not enabled["patent"]:
                self.patent_watcher.configure(None)
                self.patent_watcher.stop()
            elif self._enable_watchers:
                with self._state_lock:
                    pdir = self.active_patent_dir
                if (not pdir or not Path(pdir).is_dir()) and self.config.last_patent and Path(self.config.last_patent).is_dir():
                    try:
                        self.open_patent(self.config.last_patent, emit_event=False)
                    except OSError:
                        pass
                elif pdir and Path(pdir).is_dir():
                    self.patent_watcher.configure(Path(pdir))

            if callable(self.on_modules_changed):
                try:
                    self.on_modules_changed(features)
                except Exception:
                    pass

            wb = self.config.active_workbench
            self.broker.publish("SETTINGS_UPDATED", {"features": features, "active_workbench": wb})
            return _json_response({"features": features, "active_workbench": wb})

        @app.put("/api/workbench")
        def put_workbench():
            body = request.json or {}
            try:
                wb = self.config.set_active_workbench(str(body.get("workbench", "paper")).strip())
                return _json_response({"active_workbench": wb})
            except ValueError as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.put("/api/settings/close-action")
        def put_close_action():
            body = request.json or {}
            val = self.config.set_close_action(str(body.get("close_action", "ask")).strip())
            self.broker.publish("SETTINGS_UPDATED", {"close_action": val})
            return _json_response({"close_action": val})

        @app.put("/api/settings")
        def put_settings():
            body = request.json or {}
            patch = body.get("compiler", body)
            updated = self.config.update_compiler(patch)
            if self._enable_watchers:
                self.watcher.update_options(
                    auto_compile=updated["auto_compile"],
                    debounce_ms=updated["debounce_ms"],
                )
            payload: dict = {"compiler": updated}
            if "close_action" in body:
                payload["close_action"] = self.config.set_close_action(str(body["close_action"]).strip())
            self.broker.publish("SETTINGS_UPDATED", payload)
            return _json_response(payload)

        @app.put("/api/settings/updater")
        def put_settings_updater():
            if not self._is_allowed_local_origin():
                return _json_response({"error": "Forbidden origin"}, status=403)
            body = request.json or {}
            enabled = self.config.set_auto_check_update(bool(body.get("auto_check_update", True)))
            self.broker.publish("SETTINGS_UPDATED", {"auto_check_update": enabled})
            return _json_response({"auto_check_update": enabled})

        @app.put("/api/settings/autostart")
        def put_settings_autostart():
            if not self._is_allowed_local_origin():
                return _json_response({"error": "Forbidden origin"}, status=403)
            body = request.json or {}
            enabled = bool(body.get("auto_start", False))
            try:
                res = set_windows_autostart(enabled)
            except OSError as exc:
                return _json_response({"error": f"设置开机自启失败: {exc}"}, status=500)
            actual = self.config.set_auto_start(bool(res.get("enabled", False)))
            self.broker.publish("SETTINGS_UPDATED", {"auto_start": actual})
            return _json_response(
                {
                    "auto_start": actual,
                    "supported": bool(res.get("supported", False)),
                    "message": str(res.get("message", "")),
                }
            )

        @app.get("/api/updater/status")
        def get_updater_status():
            return _json_response(self.updater.get_status())

        @app.post("/api/updater/check")
        def post_updater_check():
            if not self._is_allowed_local_origin():
                return _json_response({"error": "Forbidden origin"}, status=403)
            body = request.json or {}
            async_run = bool(body.get("async_run", False))
            status_payload = self.updater.check_now(async_run=async_run)
            return _json_response(status_payload)

        @app.post("/api/updater/download")
        def post_updater_download():
            if not self._is_allowed_local_origin():
                return _json_response({"error": "Forbidden origin"}, status=403)
            try:
                status_payload = self.updater.start_download()
                return _json_response(status_payload)
            except ValueError as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.post("/api/updater/install")
        def post_updater_install():
            if not self._is_allowed_local_origin():
                return _json_response({"error": "Forbidden origin"}, status=403)
            body = request.json or {}
            silent = bool(body.get("silent", True))
            try:
                status_payload = self.updater.install_downloaded(
                    silent=silent,
                    on_before_exit=self.request_exit_fn,
                )
                return _json_response(status_payload)
            except (ValueError, OSError) as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.get("/api/settings/compiler/check")
        def get_compiler_check():
            preview = dict(self.config.compiler)
            if request.query.getunicode("tex_bin_dir") is not None:
                preview["tex_bin_dir"] = _qstr("tex_bin_dir")
            if request.query.getunicode("perl_path") is not None:
                preview["perl_path"] = _qstr("perl_path")
            return _json_response(check_toolchain(preview))

        @app.get("/api/settings/compiler/scan")
        def get_compiler_scan():
            return _json_response(
                {
                    "installations": scan_local_tex_installations(force_refresh=True),
                    "mirrors": CTAN_MIRRORS,
                }
            )

        @app.get("/api/settings/compiler/install/status")
        def get_compiler_install_status():
            return _json_response(self.tex_installer.get_status())

        @app.post("/api/settings/compiler/install")
        def post_compiler_install():
            body = request.json or {}
            action = str(body.get("action", "")).strip()
            options = body.get("options") if isinstance(body.get("options"), dict) else {}
            try:
                status = self.tex_installer.start_action(
                    action=action,
                    options=options,
                    compiler_settings=self.config.compiler,
                )
                return _json_response(status, status=202)
            except ValueError as exc:
                return _json_response({"error": str(exc)}, status=400)
            except RuntimeError as exc:
                return _json_response({"error": str(exc)}, status=409)

        @app.post("/api/settings/compiler/install/cancel")
        def post_compiler_install_cancel():
            return _json_response(self.tex_installer.cancel())

        @app.post("/api/settings/select-dir")
        def post_select_dir():
            if not self.folder_dialog_fn:
                return _json_response({"error": "Native folder dialog unavailable in headless mode"}, status=400)
            try:
                selected = self.folder_dialog_fn()
            except Exception as exc:
                return _json_response({"error": str(exc)}, status=500)
            return _json_response({"path": selected or ""})

        @app.get("/api/companions/templates")
        def get_companion_templates():
            templates = [
                {"key": k, "default_filename": v["default_filename"], "label": v["label"]}
                for k, v in COMPANION_TEMPLATES.items()
            ]
            return _json_response({"templates": templates})

        @app.get("/api/companions/content")
        def get_companion_content():
            name = _qstr("manuscript", self.active_manuscript)
            filename = _qstr("file")
            try:
                mdir = self._manuscript_dir(name)
                return _json_response(read_companion_content(mdir, filename))
            except (ValueError, FileNotFoundError) as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.post("/api/companions")
        def post_companion():
            name = _qstr("manuscript", self.active_manuscript)
            body = request.json or {}
            template_key = str(body.get("template", "title_page")).strip()
            filename = str(body.get("filename", "")).strip()
            try:
                mdir = self._manuscript_dir(name)
                created = create_companion_file(mdir, template_key, filename)
            except FileExistsError as exc:
                return _json_response({"error": str(exc)}, status=409)
            except (ValueError, FileNotFoundError) as exc:
                return _json_response({"error": str(exc)}, status=400)

            with self._state_lock:
                root_path = self.workspace_info.get("project_root", "")
                if root_path:
                    self.workspace_info = scan_workspace(root_path)
            ws_payload = self.get_workspace_payload()
            self.broker.publish("WORKSPACE_UPDATED", ws_payload)
            return _json_response({"created": created, "workspace": ws_payload}, status=201)

        @app.post("/api/compile")
        def post_compile():
            if not self.is_module_enabled("paper"):
                return self._module_disabled_response("paper")
            body = request.json or {}
            name = str(body.get("manuscript") or self.active_manuscript).strip()
            baseline = body["baseline"] if "baseline" in body else ...
            engine = body.get("engine")
            target_tex = str(body.get("target_tex", "")).strip()
            try:
                status = self.trigger_compile(name, baseline=baseline, engine=engine, target_tex=target_tex)
                return _json_response(status, status=202)
            except (ValueError, FileNotFoundError) as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.get("/api/compile/status")
        def get_compile_status():
            name = _qstr("manuscript", self.active_manuscript)
            with self._state_lock:
                ws = self.workspace
            return _json_response(self.coordinator.get_status(name, ws=ws))

        @app.get("/api/pdf/<kind>")
        def get_pdf(kind: str):
            if kind not in ("clean", "diff", "companion"):
                return _json_response({"error": "Invalid PDF kind"}, status=400)
            name = _qstr("manuscript", self.active_manuscript)
            with self._state_lock:
                ws = self.workspace
            status = self.coordinator.get_status(name, ws=ws)
            if kind == "clean":
                pdf_str = status.get("clean_pdf", "")
            elif kind == "diff":
                pdf_str = status.get("diff_pdf", "")
            else:
                file_name = _qstr("file")
                pdf_str = status.get("companion_pdfs", {}).get(file_name, "")
            if not pdf_str or not Path(pdf_str).is_file():
                return _json_response({"error": f"{kind}.pdf not compiled yet"}, status=404)
            data = Path(pdf_str).read_bytes()
            return HTTPResponse(
                body=data,
                status=200,
                headers={
                    "Content-Type": "application/pdf",
                    "Content-Length": str(len(data)),
                    "Cache-Control": "no-store",
                },
            )

        @app.get("/api/diff/hunks")
        def get_diff_hunks():
            name = _qstr("manuscript", self.active_manuscript)
            try:
                mdir, diff_tex, hunks = self._load_manuscript_hunks(name)
            except (ValueError, FileNotFoundError) as exc:
                return _json_response({"error": str(exc)}, status=400)
            todo_doc = self.todo_mgr.load(mdir)
            linkage = compute_rebuttal_linkage(todo_doc["items"], hunks)
            return _json_response(
                {
                    "manuscript": name,
                    "has_diff_tex": diff_tex is not None,
                    "hunks": hunks,
                    "linkage": linkage,
                }
            )

        @app.post("/api/pdf/export")
        def post_export_paper():
            if not self.is_module_enabled("paper"):
                return self._module_disabled_response("paper")
            body = request.json or {}
            name = str(body.get("manuscript") or self.active_manuscript).strip()
            kind = str(body.get("kind") or "diff_pdf").strip().lower()
            annotate_tags = bool(body.get("annotate_tags", False))
            letter_fmt = str(body.get("letter_format") or "md").strip().lower()
            letter_fmt = letter_fmt if letter_fmt in ("md", "tex") else "md"
            include_refs = bool(body.get("include_diff_refs", True))
            raw_pm = body.get("page_map")
            page_map = (
                {str(k): int(v) for k, v in raw_pm.items() if isinstance(v, int)}
                if isinstance(raw_pm, dict)
                else {}
            )

            try:
                mdir, diff_tex, hunks = self._load_manuscript_hunks(name)
                with self._state_lock:
                    ws = self.workspace
                if not ws:
                    raise ValueError("No workspace opened")
                status = self.coordinator.get_status(name, ws=ws)
                todo_doc = self.todo_mgr.load(mdir)
                linkage = compute_rebuttal_linkage(todo_doc["items"], hunks, page_map=page_map)
                hunk_to_revs = linkage["hunk_to_todos"]

                def _resolve_diff_artifacts() -> tuple[Path | None, Path | None]:
                    pdf_src = Path(status["diff_pdf"]) if status.get("diff_pdf") and Path(status["diff_pdf"]).is_file() else None
                    tex_src = diff_tex
                    if annotate_tags and diff_tex is not None and hunk_to_revs:
                        if kind in ("diff_pdf", "bundle"):
                            engine = status.get("engine") or todo_doc.get("engine") or "auto"
                            tagged_pdf, tagged_tex = build_annotated_diff_pdf(
                                ws=ws,
                                manuscript_name=name,
                                hunk_to_reviewers=hunk_to_revs,
                                engine=engine,
                                compiler_settings=self.config.compiler,
                            )
                            return tagged_pdf, tagged_tex
                        annotated_str = annotate_diff_tex_with_tags(
                            diff_tex.read_text(encoding="utf-8", errors="replace"),
                            hunks,
                            hunk_to_revs,
                        )
                        tagged_tmp = diff_tex.with_name("diff_tagged.tex")
                        tagged_tmp.write_text(annotated_str, encoding="utf-8")
                        return pdf_src, tagged_tmp
                    return pdf_src, tex_src

                if kind == "bundle":
                    explicit = str(body.get("output_path", "")).strip()
                    if explicit:
                        bundle_dir = Path(explicit).expanduser().resolve()
                    elif body.get("pick_save_path") and self.folder_dialog_fn:
                        picked = self.folder_dialog_fn()
                        if not picked:
                            return _json_response({"cancelled": True})
                        bundle_dir = (Path(picked).expanduser().resolve() / f"rebuttal_bundle_{name}").resolve()
                    else:
                        bundle_dir = (mdir / f"rebuttal_bundle_{name}").resolve()

                    bundle_dir.mkdir(parents=True, exist_ok=True)
                    exported_files: list[str] = []

                    marked_pdf, marked_tex = _resolve_diff_artifacts()
                    if marked_pdf and marked_pdf.is_file():
                        dst = bundle_dir / f"{name}_marked.pdf"
                        shutil.copy2(marked_pdf, dst)
                        exported_files.append(str(dst))
                    if marked_tex and marked_tex.is_file():
                        dst = bundle_dir / f"{name}_diff.tex"
                        shutil.copy2(marked_tex, dst)
                        exported_files.append(str(dst))

                    clean_str = status.get("clean_pdf", "")
                    if clean_str and Path(clean_str).is_file():
                        dst = bundle_dir / f"{name}_clean.pdf"
                        shutil.copy2(clean_str, dst)
                        exported_files.append(str(dst))

                    letter_text = self.todo_mgr.export_response_letter(
                        mdir,
                        fmt=letter_fmt,
                        hunks=hunks,
                        page_map=page_map,
                        include_diff_refs=include_refs,
                    )
                    letter_dst = bundle_dir / f"response_letter_{name}.{letter_fmt}"
                    letter_dst.write_text(letter_text, encoding="utf-8")
                    exported_files.append(str(letter_dst))

                    trace_dst = bundle_dir / "revision_trace_map.json"
                    trace_payload = {
                        "manuscript": name,
                        "annotated_pdf_tags": bool(annotate_tags and hunk_to_revs),
                        "page_map": page_map,
                        "linkage_summary": linkage["summary"],
                        "hunks": [
                            {k: v for k, v in h.items() if k not in ("span_start", "span_end", "in_math")}
                            for h in hunks
                        ],
                        "hunk_to_todos": hunk_to_revs,
                        "unlinked_revised_todos": linkage["unlinked_revised_todos"],
                        "orphan_hunks": linkage["orphan_hunks"],
                    }
                    trace_dst.write_text(json.dumps(trace_payload, ensure_ascii=False, indent=2), encoding="utf-8")
                    exported_files.append(str(trace_dst))
                    return _json_response(
                        {
                            "cancelled": False,
                            "exported_path": str(bundle_dir),
                            "files": exported_files,
                        }
                    )

                if kind == "clean_pdf":
                    clean_str = status.get("clean_pdf", "")
                    if not clean_str or not Path(clean_str).is_file():
                        raise FileNotFoundError("尚未生成 Clean PDF，请先执行一次编译。")
                    src_path = Path(clean_str)
                    out_path = self._resolve_export_target(
                        body=body,
                        default_dir=mdir,
                        default_filename=f"{name}_clean.pdf",
                        required_ext=".pdf",
                        file_types=("PDF 文档 (*.pdf)", "所有文件 (*.*)"),
                    )
                elif kind == "diff_tex":
                    _, marked_tex = _resolve_diff_artifacts()
                    if not marked_tex or not marked_tex.is_file():
                        raise FileNotFoundError("尚未生成带修改痕迹的 diff.tex，请先选择历史基准并执行 Diff 编译。")
                    src_path = marked_tex
                    out_path = self._resolve_export_target(
                        body=body,
                        default_dir=mdir,
                        default_filename=f"{name}_diff.tex",
                        required_ext=".tex",
                        file_types=("LaTeX 源码 (*.tex)", "所有文件 (*.*)"),
                    )
                elif kind == "diff_pdf":
                    marked_pdf, _ = _resolve_diff_artifacts()
                    if not marked_pdf or not marked_pdf.is_file():
                        raise FileNotFoundError("尚未生成带修改痕迹的 Diff PDF，请先选择历史基准并执行 Diff 编译。")
                    src_path = marked_pdf
                    out_path = self._resolve_export_target(
                        body=body,
                        default_dir=mdir,
                        default_filename=f"{name}_marked.pdf",
                        required_ext=".pdf",
                        file_types=("PDF 文档 (*.pdf)", "所有文件 (*.*)"),
                    )
                else:
                    return _json_response({"error": f"Unsupported paper export kind: {kind}"}, status=400)

                if out_path is None:
                    return _json_response({"cancelled": True})
                out_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_path, out_path)
                return _json_response({"cancelled": False, "exported_path": str(out_path), "files": [str(out_path)]})
            except (ValueError, FileNotFoundError, CompileError, OSError) as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.get("/api/bilingual")
        def get_bilingual():
            if not self.is_module_enabled("paper"):
                return self._module_disabled_response("paper")
            name = _qstr("manuscript", self.active_manuscript)
            try:
                mdir = self._manuscript_dir(name)
                return _json_response(load_bilingual_state(mdir))
            except (ValueError, FileNotFoundError) as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.put("/api/bilingual")
        def put_bilingual():
            if not self.is_module_enabled("paper"):
                return self._module_disabled_response("paper")
            body = request.json or {}
            name = str(body.get("manuscript") or self.active_manuscript).strip()
            translations = body.get("translations")
            if not isinstance(translations, list):
                return _json_response({"error": "translations must be a list of {id, zh_text}"}, status=400)
            export_md = bool(body.get("export_markdown", True))
            try:
                mdir = self._manuscript_dir(name)
                state = save_bilingual_translations(mdir, translations, export_markdown=export_md)
            except (ValueError, FileNotFoundError, OSError) as exc:
                return _json_response({"error": str(exc)}, status=400)
            self.broker.publish("BILINGUAL_UPDATED", {"manuscript": name, "summary": state["summary"], "zh_markdown_exists": state["zh_markdown_exists"]})
            return _json_response(state)

        @app.post("/api/bilingual/export")
        def post_bilingual_export():
            if not self.is_module_enabled("paper"):
                return self._module_disabled_response("paper")
            body = request.json or {}
            name = str(body.get("manuscript") or self.active_manuscript).strip()
            mode = str(body.get("mode") or "zh_only").strip().lower()
            mode = mode if mode in ("zh_only", "side_by_side") else "zh_only"
            try:
                mdir = self._manuscript_dir(name)
                content = export_bilingual_markdown(mdir, mode=mode)
                default_name = f"{name}_bilingual.md" if mode == "side_by_side" else f"{name}_zh.md"
                out_path = self._resolve_export_target(
                    body=body,
                    default_dir=mdir,
                    default_filename=default_name,
                    required_ext=".md",
                    file_types=("Markdown 文档 (*.md)", "所有文件 (*.*)"),
                )
                if out_path is None:
                    return _json_response({"cancelled": True})
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(content, encoding="utf-8")
                return _json_response({"cancelled": False, "exported_path": str(out_path), "mode": mode})
            except (ValueError, FileNotFoundError, OSError) as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.get("/api/paper/insights")
        def get_paper_insights():
            if not self.is_module_enabled("paper"):
                return self._module_disabled_response("paper")
            name = _qstr("manuscript", self.active_manuscript)
            try:
                return _json_response(self.get_paper_insights_report(name))
            except (ValueError, FileNotFoundError) as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.get("/api/events")
        def sse_events():
            response.content_type = "text/event-stream; charset=utf-8"
            response.set_header("Cache-Control", "no-cache")
            response.set_header("X-Accel-Buffering", "no")

            client_q = self.broker.subscribe()

            def stream():
                try:
                    yield ": connected\n\n"
                    while True:
                        try:
                            msg = client_q.get(timeout=15)
                            yield msg
                        except queue.Empty:
                            yield ": keepalive\n\n"
                finally:
                    self.broker.unsubscribe(client_q)

            return stream()

        # ---------------- Patent Management Routes ----------------

        @app.get("/api/patents/state")
        def get_patent_state():
            return _json_response(self.get_patent_state_payload())

        @app.post("/api/patents/open")
        def post_patent_open():
            if not self.is_module_enabled("patent"):
                return self._module_disabled_response("patent")
            body = request.json or {}
            path_str = str(body.get("path", "")).strip()
            if not path_str:
                return _json_response({"error": "Missing patent directory path"}, status=400)
            return _json_response(
                self.open_patent(
                    path_str,
                    title=str(body.get("name", "")).strip(),
                    patent_type=str(body.get("patent_type", "invention")).strip(),
                )
            )

        @app.post("/api/patents/create")
        def post_patent_create():
            if not self.is_module_enabled("patent"):
                return self._module_disabled_response("patent")
            body = request.json or {}
            parent_dir = str(body.get("parent_dir", "")).strip()
            folder_name = str(body.get("folder_name", "")).strip()
            title = str(body.get("title", "")).strip() or folder_name
            patent_type = str(body.get("patent_type", "invention")).strip()
            if not parent_dir or not folder_name or any(sep in folder_name for sep in ("/", "\\", "..")):
                return _json_response({"error": "无效的父目录或专利文件夹名"}, status=400)
            target = Path(parent_dir).expanduser().resolve() / folder_name
            return _json_response(self.open_patent(str(target), title=title, patent_type=patent_type), status=201)

        @app.post("/api/patents/demo")
        def post_patent_demo():
            if not self.is_module_enabled("patent"):
                return self._module_disabled_response("patent")
            demo_dir = ensure_demo_patent(self.patent_mgr)
            return _json_response(self.open_patent(str(demo_dir)))

        @app.patch("/api/patents/history")
        def patch_patent_history():
            body = request.json or {}
            path_str = str(body.get("path", "")).strip()
            if not path_str:
                return _json_response({"error": "Missing patent path"}, status=400)
            if "name" in body:
                self.config.rename_patent(path_str, str(body["name"]))
            if "pinned" in body:
                self.config.set_patent_pinned(path_str, bool(body["pinned"]))
            return _json_response({"patent_history": self.config.patent_history})

        @app.delete("/api/patents/history")
        def delete_patent_history():
            body = request.json or {}
            path_str = str(body.get("path", "")).strip()
            if not path_str:
                return _json_response({"error": "Missing patent path"}, status=400)
            history = self.config.remove_patent(path_str)
            with self._state_lock:
                if self.active_patent_dir and Path(self.active_patent_dir).resolve() == Path(path_str).resolve():
                    self.active_patent_dir = ""
                    if self._enable_watchers:
                        self.patent_watcher.configure(None)
            return _json_response({"patent_history": history, "alerts": collect_all_patent_alerts(self.config)})

        @app.put("/api/patents/meta")
        def put_patent_meta():
            body = request.json or {}
            try:
                pdir = self._active_patent_path()
                meta = self.patent_mgr.save_meta(pdir, body)
                self.config.record_patent(
                    str(pdir),
                    name=str(meta.get("title") or pdir.name),
                    patent_type=str(meta.get("patent_type") or "invention"),
                    stage=str(meta.get("stage") or "drafting"),
                )
                state = self.get_patent_state_payload()
                self.broker.publish("PATENT_UPDATED", state)
                return _json_response(state)
            except (ValueError, OSError) as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.get("/api/patents/document")
        def get_patent_document():
            rel = _qstr("rel", "disclosure.md")
            rev = _qstr("rev")
            try:
                pdir = self._active_patent_path()
                return _json_response(self.patent_mgr.preview_document(pdir, rel, rev))
            except (ValueError, FileNotFoundError) as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.put("/api/patents/markdown")
        def put_patent_markdown():
            if not self.is_module_enabled("patent"):
                return self._module_disabled_response("patent")
            body = request.json or {}
            rel = str(body.get("rel", "disclosure.md")).strip().replace("\\", "/").lstrip("/")
            content = str(body.get("content", ""))
            try:
                pdir = self._active_patent_path()
                target = (pdir / rel).resolve()
                if pdir not in target.parents or target.suffix.lower() != ".md":
                    raise ValueError("仅支持保存当前专利目录内的 .md 文件")
                target.write_text(content, encoding="utf-8")
                doc = self.patent_mgr.preview_document(pdir, rel)
                numerals = self.patent_mgr.check_reference_numerals(pdir)
                return _json_response({"document": doc, "numeral_check": numerals})
            except (ValueError, OSError) as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.post("/api/patents/export-docx")
        def post_patent_export_docx():
            if not self.is_module_enabled("patent"):
                return self._module_disabled_response("patent")
            body = request.json or {}
            rel_md = str(body.get("source_md", "disclosure.md")).strip()
            out_name = str(body.get("filename", "")).strip()
            do_snapshot = bool(body.get("snapshot", False))
            try:
                pdir = self._active_patent_path()
                src_md = (pdir / rel_md).resolve()
                if not src_md.is_file():
                    raise FileNotFoundError(f"未找到 Markdown 源稿: {rel_md}")
                meta = self.patent_mgr.load_meta(pdir)
                if not out_name:
                    stem = (meta.get("title") or pdir.name).strip()[:40]
                    for bad in ('\\', '/', ':', '*', '?', '"', '<', '>', '|'):
                        stem = stem.replace(bad, "_")
                    out_name = f"{stem}_交底书.docx"
                if not out_name.lower().endswith(".docx"):
                    out_name += ".docx"
                default_dir = pdir / "submissions"
                out_path = self._resolve_export_target(
                    body=body,
                    default_dir=default_dir,
                    default_filename=Path(out_name).name,
                    required_ext=".docx",
                    file_types=("Word 文档 (*.docx)", "所有文件 (*.*)"),
                )
                if out_path is None:
                    return _json_response({"cancelled": True})
                out_path.parent.mkdir(parents=True, exist_ok=True)
                export_markdown_to_docx(src_md.read_text(encoding="utf-8", errors="replace"), pdir, out_path, meta=meta)
                exported_rel = ""
                try:
                    exported_rel = out_path.relative_to(pdir.resolve()).as_posix()
                except ValueError:
                    exported_rel = ""
                if do_snapshot and exported_rel:
                    create_snapshot(pdir, f"export: 生成交底书 {out_path.name}")
                state = self.get_patent_state_payload()
                self.broker.publish("PATENT_UPDATED", state)
                return _json_response(
                    {
                        "cancelled": False,
                        "exported_path": str(out_path),
                        "exported_rel": exported_rel,
                        "state": state,
                    }
                )
            except (ValueError, FileNotFoundError, RuntimeError, OSError) as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.get("/api/patents/diff")
        def get_patent_diff():
            self.wake_from_idle()
            left_rel = _qstr("left_rel", "disclosure.md")
            left_rev = _qstr("left_rev")
            right_rel = _qstr("right_rel", "disclosure.md")
            right_rev = _qstr("right_rev")
            try:
                pdir = self._active_patent_path()
                fut = self._diff_pool.submit(
                    self.patent_mgr.diff_documents,
                    pdir,
                    left_rel,
                    left_rev,
                    right_rel,
                    right_rev,
                )
                return _json_response(fut.result(timeout=30))
            except (ValueError, FileNotFoundError) as exc:
                return _json_response({"error": str(exc)}, status=400)
            except TimeoutError:
                return _json_response({"error": "文档对比超时，请缩小对比文件体积后重试"}, status=504)

        @app.get("/api/patents/snapshots")
        def get_patent_snapshots():
            try:
                pdir = self._active_patent_path()
                return _json_response({"snapshots": list_snapshots(pdir)})
            except ValueError as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.post("/api/patents/snapshots")
        def post_patent_snapshot():
            if not self.is_module_enabled("patent"):
                return self._module_disabled_response("patent")
            body = request.json or {}
            msg = str(body.get("message", "")).strip() or "chore(patent): save snapshot"
            tag = str(body.get("tag", "")).strip()
            try:
                pdir = self._active_patent_path()
                res = create_snapshot(pdir, msg, tag=tag)
                state = self.get_patent_state_payload()
                self.broker.publish("PATENT_UPDATED", state)
                return _json_response({"snapshot": res, "state": state})
            except (ValueError, RuntimeError) as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.get("/api/patents/figures/<filename>")
        def get_patent_figure(filename: str):
            try:
                pdir = self._active_patent_path()
                figs_dir = (pdir / "figures").resolve()
                target = (figs_dir / _utf8_route_param(filename)).resolve()
                if figs_dir not in target.parents or not target.is_file():
                    return HTTPResponse(body="Not Found", status=404)
                ctype = MIME_OVERRIDES.get(target.suffix.lower()) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
                return HTTPResponse(
                    body=target.read_bytes(),
                    status=200,
                    headers={"Content-Type": ctype, "Cache-Control": "no-store"},
                )
            except ValueError as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.post("/api/patents/figures/import")
        def post_patent_figure_import():
            import shutil

            body = request.json or {}
            try:
                pdir = self._active_patent_path()
                figs_dir = pdir / "figures"
                figs_dir.mkdir(exist_ok=True)
                src_path_str = str(body.get("source_path", "")).strip()
                if body.get("pick_dialog"):
                    if not self.file_dialog_fn:
                        return _json_response({"error": "原生文件选择框在无头模式下不可用"}, status=400)
                    picked = self.file_dialog_fn()
                    if not picked:
                        return _json_response({"cancelled": True})
                    src_path_str = picked

                if not src_path_str:
                    return _json_response({"error": "请选择有效图片文件"}, status=400)
                src = Path(src_path_str).expanduser().resolve()
                if not src.is_file() or src.suffix.lower() not in IMAGE_SUFFIXES:
                    return _json_response({"error": "仅支持 PNG/JPG/SVG/WEBP/BMP 格式图片"}, status=400)
                dst = figs_dir / src.name
                if src != dst.resolve():
                    shutil.copy2(src, dst)
                meta = self.patent_mgr.load_meta(pdir)
                figs = list(meta.get("figures") or [])
                if not any(isinstance(f, dict) and f.get("filename") == dst.name for f in figs):
                    figs.append({"filename": dst.name, "caption": str(body.get("caption") or f"图{len(figs) + 1} {dst.stem}")})
                    self.patent_mgr.save_meta(pdir, {"figures": figs})
                return _json_response({"cancelled": False, "filename": dst.name, "state": self.get_patent_state_payload()})
            except (ValueError, OSError) as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.get("/api/patents/numerals/check")
        def get_patent_numerals_check():
            try:
                pdir = self._active_patent_path()
                return _json_response(self.patent_mgr.check_reference_numerals(pdir))
            except ValueError as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.delete("/api/patents/figures/<filename>")
        def delete_patent_figure(filename: str):
            try:
                pdir = self._active_patent_path()
                self.patent_mgr.delete_figure(pdir, _utf8_route_param(filename))
                state = self.get_patent_state_payload()
                self.broker.publish("PATENT_UPDATED", state)
                return _json_response({"state": state})
            except (ValueError, FileNotFoundError, OSError) as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.post("/api/patents/insert-snippet")
        def post_patent_insert_snippet():
            body = request.json or {}
            snippet = str(body.get("snippet", ""))
            section_heading = str(body.get("section_heading", ""))
            try:
                pdir = self._active_patent_path()
                res = self.patent_mgr.insert_snippet_into_disclosure(pdir, snippet, section_heading)
                state = self.get_patent_state_payload()
                self.broker.publish("PATENT_UPDATED", state)
                return _json_response({**res, "state": state})
            except (ValueError, OSError) as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.post("/api/patents/feedback/raw")
        def post_patent_feedback_raw():
            body = request.json or {}
            try:
                pdir = self._active_patent_path()
                doc = self.patent_mgr.add_raw_feedback_batch(
                    pdir,
                    source_label=str(body.get("source_label", "")),
                    raw_text=str(body.get("raw_text", "")),
                )
                return _json_response({"feedback": doc})
            except ValueError as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.post("/api/patents/feedback/import-docx")
        def post_patent_feedback_import_docx():
            body = request.json or {}
            rel = str(body.get("rel", "")).strip()
            try:
                pdir = self._active_patent_path()
                return _json_response(self.patent_mgr.import_docx_comments_to_feedback(pdir, rel))
            except (ValueError, FileNotFoundError) as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.post("/api/patents/feedback/items")
        def post_patent_feedback_item():
            body = request.json or {}
            try:
                pdir = self._active_patent_path()
                doc = self.patent_mgr.add_feedback_item(pdir, body)
                return _json_response({"feedback": doc})
            except ValueError as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.patch("/api/patents/feedback/items/<item_id>")
        def patch_patent_feedback_item(item_id: str):
            body = request.json or {}
            try:
                pdir = self._active_patent_path()
                doc = self.patent_mgr.update_feedback_item(pdir, item_id, body)
                return _json_response({"feedback": doc})
            except KeyError as exc:
                return _json_response({"error": str(exc)}, status=404)
            except ValueError as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.delete("/api/patents/feedback/items/<item_id>")
        def delete_patent_feedback_item(item_id: str):
            try:
                pdir = self._active_patent_path()
                doc = self.patent_mgr.delete_feedback_item(pdir, item_id)
                return _json_response({"feedback": doc})
            except KeyError as exc:
                return _json_response({"error": str(exc)}, status=404)
            except ValueError as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.get("/api/patents/feedback/export")
        def get_patent_feedback_export():
            fmt = _qstr("format", "md").lower()
            try:
                pdir = self._active_patent_path()
                md = self.patent_mgr.export_reply_sheet_md(pdir)
                if fmt == "docx":
                    out = pdir / "submissions" / "代理沟通确认单.docx"
                    export_markdown_to_docx(md, pdir, out)
                    return _json_response(
                        {
                            "format": "docx",
                            "exported_path": str(out.resolve()),
                            "exported_rel": f"submissions/{out.name}",
                            "content": md,
                        }
                    )
                return _json_response({"format": "md", "content": md})
            except ValueError as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.post("/api/patents/feedback/export")
        def post_patent_feedback_export():
            body = request.json or {}
            fmt = str(body.get("format") or "docx").strip().lower()
            fmt = fmt if fmt in ("md", "docx") else "docx"
            try:
                pdir = self._active_patent_path()
                md = self.patent_mgr.export_reply_sheet_md(pdir)
                default_name = "代理沟通确认单.docx" if fmt == "docx" else "代理沟通确认单.md"
                ft = ("Word 文档 (*.docx)", "所有文件 (*.*)") if fmt == "docx" else ("Markdown 文件 (*.md)", "所有文件 (*.*)")
                out_path = self._resolve_export_target(
                    body=body,
                    default_dir=pdir / "submissions",
                    default_filename=default_name,
                    required_ext=f".{fmt}",
                    file_types=ft,
                )
                if out_path is None:
                    return _json_response({"cancelled": True})
                out_path.parent.mkdir(parents=True, exist_ok=True)
                if fmt == "docx":
                    export_markdown_to_docx(md, pdir, out_path)
                else:
                    out_path.write_text(md, encoding="utf-8")
                exported_rel = ""
                try:
                    exported_rel = out_path.relative_to(pdir.resolve()).as_posix()
                except ValueError:
                    exported_rel = ""
                state = self.get_patent_state_payload()
                if exported_rel:
                    self.broker.publish("PATENT_UPDATED", state)
                return _json_response(
                    {
                        "cancelled": False,
                        "format": fmt,
                        "exported_path": str(out_path),
                        "exported_rel": exported_rel,
                        "content": md,
                    }
                )
            except (ValueError, FileNotFoundError, OSError) as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.post("/api/system/reveal")
        def post_system_reveal():
            if not self._is_allowed_local_origin():
                return _json_response({"error": "Forbidden origin"}, status=403)
            body = request.json or {}
            target_str = str(body.get("path", "")).strip()
            if not target_str:
                return _json_response({"error": "Missing path"}, status=400)
            target = Path(target_str).expanduser().resolve()
            if not target.exists():
                return _json_response({"error": "路径不存在"}, status=404)
            if os.name == "nt":
                args = ["explorer.exe", f"/select,{target}"] if target.is_file() else ["explorer.exe", str(target)]
                subprocess.Popen(args)
            return _json_response({"ok": True})

        @app.get("/api/patents/alerts")
        def get_patent_alerts():
            return _json_response(
                {
                    "alerts": collect_all_patent_alerts(self.config),
                    "reminders": self._reminders_view(),
                }
            )

        @app.get("/api/patents/reminders/projects")
        def get_patent_reminder_projects():
            return _json_response({"projects": list_patent_reminder_overview(self.config)})

        @app.put("/api/patents/reminders/projects")
        def put_patent_reminder_projects():
            body = request.json or {}
            if "all_enabled" in body:
                self.config.set_all_patent_reminders(bool(body["all_enabled"]))
            else:
                path_str = str(body.get("path", "")).strip()
                if not path_str:
                    return _json_response({"error": "Missing patent path"}, status=400)
                self.config.set_patent_reminder_enabled(path_str, bool(body.get("reminder_enabled", True)))
            state = self.get_patent_state_payload()
            self.broker.publish("PATENT_UPDATED", state)
            return _json_response(
                {
                    "projects": list_patent_reminder_overview(self.config),
                    "alerts": state["alerts"],
                    "patent_history": state["patent_history"],
                }
            )

        @app.put("/api/patents/reminders/settings")
        def put_patent_reminder_settings():
            body = request.json or {}
            task_info = None
            try:
                if "task_enabled" in body:
                    daily_time = str(body.get("daily_time") or self.config.reminders.get("daily_time") or "09:30")
                    task_info = set_windows_reminder_task(bool(body["task_enabled"]), daily_time=daily_time)
                updated = self.config.update_reminders(body)
                return _json_response(
                    {
                        "reminders": self._reminders_view(),
                        "task": task_info,
                        "alerts": collect_all_patent_alerts(self.config),
                    }
                )
            except (ValueError, RuntimeError) as exc:
                return _json_response({"error": str(exc)}, status=400)

        @app.post("/api/patents/reminders/test")
        def post_patent_reminder_test():
            if not self.is_module_enabled("patent"):
                return self._module_disabled_response("patent")
            body = request.json or {}
            if body.get("email_only"):
                try:
                    smtp_cfg = {**self.config.reminders.get("smtp", {}), **(body.get("smtp") or {})}
                    send_smtp_reminder(
                        smtp_cfg,
                        "Rebuttal Sidecar · 专利邮件提醒测试",
                        "您好，这是一封来自 Rebuttal Sidecar 专利管理工作台的 SMTP 测试邮件。",
                    )
                    return _json_response({"email_sent": True})
                except Exception as exc:
                    return _json_response({"error": str(exc)}, status=400)
            res = run_reminder_check(self.config, force=True)
            return _json_response(res)

        # ---------------- Lifecycle & Window Control Routes ----------------

        @app.get("/api/lifecycle/status")
        def get_lifecycle_status():
            with self._idle_lock:
                hib = self._idle_hibernated
                vis = self._ui_visible
            return _json_response(
                {
                    "hibernated": hib,
                    "sse_clients": self.broker.client_count(),
                    "visible": vis,
                    "watchers_enabled": self._enable_watchers,
                }
            )

        @app.post("/api/lifecycle/visibility")
        def post_lifecycle_visibility():
            body = request.json or {}
            visible = bool(body.get("visible", True))
            with self._idle_lock:
                self._ui_visible = visible
            if visible:
                self.wake_from_idle()
            else:
                self._schedule_idle_hibernation(delay_sec=30.0)
            with self._idle_lock:
                hib = self._idle_hibernated
            return _json_response(
                {
                    "hibernated": hib,
                    "sse_clients": self.broker.client_count(),
                    "visible": visible,
                }
            )

        @app.post("/api/window/focus")
        def post_window_focus():
            if not self._is_allowed_local_origin():
                return _json_response({"error": "Forbidden origin"}, status=403)
            body = request.json or {}
            caller_desktop = str(body.get("desktop") or "").strip()
            if caller_desktop and self.desktop_name and caller_desktop.lower() != self.desktop_name.lower():
                def _retire_hidden_instance() -> None:
                    try:
                        if callable(self.request_exit_fn):
                            self.request_exit_fn()
                        else:
                            self.stop()
                    except Exception:
                        pass

                timer = threading.Timer(0.08, _retire_hidden_instance)
                timer.daemon = True
                timer.start()
                return _json_response(
                    {"ok": False, "focused": False, "reason": "different_desktop"},
                    status=409,
                )

            ws_arg = str(body.get("workspace") or "").strip()
            self.wake_from_idle()
            if ws_arg and Path(ws_arg).is_dir():
                try:
                    self.open_workspace(ws_arg)
                except OSError:
                    pass
            focused = False
            if callable(self.focus_window_fn):
                try:
                    res = self.focus_window_fn()
                    focused = True if res is None else bool(res)
                except Exception:
                    focused = False
            if not focused:
                return _json_response({"ok": False, "focused": False, "reason": "no_window"}, status=409)
            return _json_response({"ok": True, "focused": True})

        # ---------------- MCP Server Routes ----------------

        @app.post("/mcp")
        def post_mcp():
            if not self._is_allowed_local_origin():
                return _json_response({"error": "Forbidden cross-origin MCP request"}, status=403)
            mcp_cfg = self.config.mcp
            if not mcp_cfg.get("enabled", True):
                return _json_response({"error": "MCP server is disabled in settings"}, status=403)
            if mcp_cfg.get("require_auth") and mcp_cfg.get("auth_token"):
                auth_header = (request.get_header("Authorization") or "").strip()
                expected = f"Bearer {mcp_cfg['auth_token']}"
                if not hmac.compare_digest(auth_header, expected):
                    return _json_response({"error": "Unauthorized MCP request"}, status=401)
            try:
                raw_bytes = request.body.read()
                payload = json.loads(raw_bytes.decode("utf-8")) if raw_bytes else None
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}
                return HTTPResponse(
                    body=json.dumps(err, ensure_ascii=False),
                    status=400,
                    headers={"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"},
                )
            reply, status = self.mcp_server.handle_jsonrpc(payload)
            if reply is None:
                return HTTPResponse(body="", status=status, headers={"Cache-Control": "no-store"})
            return HTTPResponse(
                body=json.dumps(reply, ensure_ascii=False),
                status=status,
                headers={"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"},
            )

        @app.get("/mcp")
        def get_mcp():
            return HTTPResponse(body="Use POST /mcp for JSON-RPC Streamable HTTP", status=405)

        @app.delete("/mcp")
        def delete_mcp():
            return HTTPResponse(body="", status=200)

        @app.get("/api/mcp/info")
        def get_mcp_info():
            if not self._is_allowed_local_origin():
                return _json_response({"error": "Forbidden origin"}, status=403)
            return _json_response(self._mcp_info_payload())

        @app.put("/api/mcp/settings")
        def put_mcp_settings():
            if not self._is_allowed_local_origin():
                return _json_response({"error": "Forbidden origin"}, status=403)
            body = request.json or {}
            patch = dict(body)
            if patch.pop("regenerate_token", False) or (
                patch.get("require_auth") and not (patch.get("auth_token") or self.config.mcp.get("auth_token"))
            ):
                patch["auth_token"] = secrets.token_urlsafe(20)
            self.config.update_mcp(patch)
            self._refresh_runtime_file()
            return _json_response(self._mcp_info_payload())

        @app.get("/api/skills")
        def get_skills_status():
            if not self._is_allowed_local_origin():
                return _json_response({"error": "Forbidden origin"}, status=403)
            with self._state_lock:
                ws = self.workspace
            return _json_response(get_skill_install_status(project_root=ws.project_root if ws else None))

        @app.post("/api/skills/install")
        def post_skills_install():
            if not self._is_allowed_local_origin():
                return _json_response({"error": "Forbidden origin"}, status=403)
            if not self.is_module_enabled("paper"):
                return self._module_disabled_response("paper")
            body = request.json or {}
            target_id = str(body.get("target_id", "")).strip()
            skill_names = body.get("skills") if isinstance(body.get("skills"), list) else None
            with self._state_lock:
                ws = self.workspace
            proj_root = ws.project_root if ws else None
            try:
                res = install_skills_to_target(target_id, skill_names=skill_names, project_root=proj_root)
                status_info = get_skill_install_status(project_root=proj_root)
                return _json_response({**res, **status_info})
            except (ValueError, OSError) as exc:
                return _json_response({"error": str(exc)}, status=400)

        # ---------------- Built-in ConPTY Terminal Routes ----------------

        @app.get("/api/terminal/info")
        def get_terminal_info():
            if not self._is_allowed_local_origin():
                return _json_response({"error": "Forbidden origin"}, status=403)
            return _json_response(
                {
                    "token": self._term_token,
                    "default_cwd": self._default_terminal_cwd(),
                    "sessions": self.terminal_mgr.list_sessions(),
                    **self.config.terminal,
                }
            )

        @app.put("/api/terminal/settings")
        def put_terminal_settings():
            if not self._check_term_auth():
                return _json_response({"error": "Unauthorized terminal request"}, status=403)
            body = request.json or {}
            updated = self.config.update_terminal(body)
            return _json_response(
                {
                    "token": self._term_token,
                    "default_cwd": self._default_terminal_cwd(),
                    **updated,
                }
            )

        @app.post("/api/terminal/sessions")
        def post_terminal_session():
            if not self._check_term_auth():
                return _json_response({"error": "Unauthorized terminal request"}, status=403)
            body = request.json or {}
            cwd = str(body.get("cwd") or self._default_terminal_cwd()).strip()
            shell = str(body.get("shell") or self.config.terminal.get("shell") or "auto").strip()
            command = str(body.get("command") or "").strip()
            title = str(body.get("title") or "").strip()
            cols = int(body.get("cols") or 100)
            rows = int(body.get("rows") or 28)
            try:
                sess = self.terminal_mgr.create_session(
                    cwd=cwd,
                    shell=shell,
                    command=command,
                    title=title,
                    cols=cols,
                    rows=rows,
                )
                return _json_response({"session": sess}, status=201)
            except (OSError, RuntimeError, ValueError) as exc:
                return _json_response({"error": str(exc)}, status=500)

        @app.get("/api/terminal/sessions/<sid>/stream")
        def stream_terminal_session(sid: str):
            if not self._check_term_auth():
                return _json_response({"error": "Unauthorized terminal stream"}, status=403)
            try:
                sess = self.terminal_mgr.get_session(sid)
            except KeyError as exc:
                return _json_response({"error": str(exc)}, status=404)

            response.content_type = "text/event-stream; charset=utf-8"
            response.set_header("Cache-Control", "no-cache")
            response.set_header("X-Accel-Buffering", "no")

            snapshot, sub_q, alive, exit_code = sess.subscribe()

            def stream():
                try:
                    yield ": connected\n\n"
                    if snapshot:
                        yield f"event: data\ndata: {json.dumps({'d': snapshot}, ensure_ascii=False)}\n\n"
                    if not alive:
                        yield f"event: exit\ndata: {json.dumps({'code': exit_code if exit_code is not None else 0})}\n\n"
                        return
                    while True:
                        try:
                            kind, payload = sub_q.get(timeout=15)
                            if kind == "data":
                                yield f"event: data\ndata: {json.dumps({'d': payload}, ensure_ascii=False)}\n\n"
                            elif kind == "exit":
                                yield f"event: exit\ndata: {json.dumps({'code': payload})}\n\n"
                                break
                        except queue.Empty:
                            yield ": keepalive\n\n"
                finally:
                    sess.unsubscribe(sub_q)

            return stream()

        @app.post("/api/terminal/sessions/<sid>/input")
        def post_terminal_input(sid: str):
            if not self._check_term_auth():
                return _json_response({"error": "Unauthorized terminal input"}, status=403)
            body = request.json or {}
            try:
                self.terminal_mgr.write_input(sid, str(body.get("data", "")))
                return _json_response({"ok": True})
            except KeyError as exc:
                return _json_response({"error": str(exc)}, status=404)

        @app.post("/api/terminal/sessions/<sid>/resize")
        def post_terminal_resize(sid: str):
            if not self._check_term_auth():
                return _json_response({"error": "Unauthorized terminal resize"}, status=403)
            body = request.json or {}
            try:
                res = self.terminal_mgr.resize_session(sid, int(body.get("cols") or 100), int(body.get("rows") or 28))
                return _json_response(res)
            except KeyError as exc:
                return _json_response({"error": str(exc)}, status=404)

        @app.delete("/api/terminal/sessions/<sid>")
        def delete_terminal_session(sid: str):
            if not self._check_term_auth():
                return _json_response({"error": "Unauthorized terminal close"}, status=403)
            try:
                self.terminal_mgr.close_session(sid)
                return _json_response({"closed": sid})
            except KeyError as exc:
                return _json_response({"error": str(exc)}, status=404)

        @app.get("/<filepath:path>")
        def static_files(filepath: str):
            return self._serve_static(filepath)

    def _resolve_export_target(
        self,
        body: dict,
        default_dir: Path,
        default_filename: str,
        required_ext: str,
        file_types: tuple[str, ...],
    ) -> Path | None:
        """Resolve an export destination via explicit output_path, native Save-As dialog, or default_dir."""
        explicit = str(body.get("output_path", "")).strip()
        if explicit:
            target = Path(explicit).expanduser().resolve()
        elif body.get("pick_save_path") and self.save_dialog_fn:
            default_dir.mkdir(parents=True, exist_ok=True)
            picked = self.save_dialog_fn(
                default_filename=default_filename,
                initial_dir=str(default_dir),
                file_types=file_types,
            )
            if not picked:
                return None
            target = Path(picked).expanduser().resolve()
        else:
            target = (default_dir / default_filename).resolve()

        if required_ext and target.suffix.lower() != required_ext.lower():
            target = target.with_name(target.name + required_ext)
        return target

    def _is_allowed_local_origin(self) -> bool:
        origin = (request.get_header("Origin") or "").strip().lower()
        if not origin or origin == "null":
            return True
        for prefix in ("http://127.0.0.1", "http://localhost", "http://[::1]"):
            if origin == prefix or origin.startswith(prefix + ":"):
                return True
        return False

    def _check_term_auth(self) -> bool:
        if not self._is_allowed_local_origin():
            return False
        token = (request.get_header("X-Sidecar-Term-Token") or _qstr("token")).strip()
        if not token:
            return False
        return hmac.compare_digest(token, self._term_token)

    def _default_terminal_cwd(self) -> str:
        if self.config.active_workbench == "patent" and self.active_patent_dir and Path(self.active_patent_dir).is_dir():
            return self.active_patent_dir
        proj = self.workspace_info.get("project_root", "")
        if proj and Path(proj).is_dir():
            return proj
        if self.active_patent_dir and Path(self.active_patent_dir).is_dir():
            return self.active_patent_dir
        return str(Path.home())

    def _terminal_env(self) -> dict[str, str]:
        base_url = f"http://127.0.0.1:{self.port}" if self.port else ""
        env = {
            "REBUTTAL_SIDECAR_URL": base_url,
            "REBUTTAL_SIDECAR_MCP_URL": f"{base_url}/mcp" if base_url else "",
            "REBUTTAL_SIDECAR_WORKSPACE": self._default_terminal_cwd(),
        }
        token = self.config.mcp.get("auth_token", "").strip()
        if self.config.mcp.get("require_auth") and token:
            env["REBUTTAL_SIDECAR_MCP_TOKEN"] = token
        return env

    def _mcp_info_payload(self) -> dict:
        base_url = f"http://127.0.0.1:{self.port}" if self.port else "http://127.0.0.1:0"
        payload = build_connection_info(base_url, self.config.mcp)
        payload["tools"] = [
            {"name": t["name"], "description": t["description"]}
            for t in self.mcp_server._active_tool_definitions()
        ]
        payload["prompts_count"] = len(self.mcp_server._active_prompt_definitions())
        return payload

    def _refresh_runtime_file(self) -> None:
        if not self.port:
            return
        mcp_cfg = self.config.mcp
        info = {
            "pid": os.getpid(),
            "port": self.port,
            "http_url": f"http://127.0.0.1:{self.port}",
            "mcp_url": f"http://127.0.0.1:{self.port}/mcp",
            "auth_token": mcp_cfg.get("auth_token", "") if mcp_cfg.get("require_auth") else "",
            "desktop": self.desktop_name,
        }
        try:
            write_runtime_info(default_runtime_path(self.config.path), info)
        except OSError:
            pass

    def _serve_static(self, rel_path: str) -> HTTPResponse:
        web_root = self.web_dir.resolve()
        target = (web_root / rel_path).resolve()
        if web_root not in target.parents and target != web_root:
            return HTTPResponse(body="Forbidden", status=403)
        if not target.is_file():
            return HTTPResponse(body="Not Found", status=404)

        stat = target.stat()
        etag = f'"{stat.st_mtime_ns:x}-{stat.st_size:x}"'
        norm_rel = rel_path.replace("\\", "/").lstrip("/")
        is_vendor = norm_rel.startswith(("vendor/", "pdfjs/")) or norm_rel == "favicon.svg"
        cache_ctrl = "public, max-age=86400" if is_vendor else "no-cache"

        if (request.get_header("If-None-Match") or "").strip() == etag:
            return HTTPResponse(
                body="",
                status=304,
                headers={"ETag": etag, "Cache-Control": cache_ctrl},
            )

        suffix = target.suffix.lower()
        content_type = MIME_OVERRIDES.get(suffix) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        data = target.read_bytes()
        return HTTPResponse(
            body=data,
            status=200,
            headers={"Content-Type": content_type, "ETag": etag, "Cache-Control": cache_ctrl},
        )

    def start(self, host: str = "127.0.0.1", port: int = 0) -> int:
        chosen_port = port
        if chosen_port == 0:
            pref = int(self.config.mcp.get("fixed_port") or 0)
            if pref > 0:
                try:
                    self._httpd = ThreadingWSGIServer((host, pref), QuietWSGIHandler)
                except OSError:
                    self._httpd = ThreadingWSGIServer((host, 0), QuietWSGIHandler)
            else:
                self._httpd = ThreadingWSGIServer((host, 0), QuietWSGIHandler)
        else:
            self._httpd = ThreadingWSGIServer((host, chosen_port), QuietWSGIHandler)

        self._httpd.set_app(self.bottle)
        self.port = self._httpd.server_address[1]
        self._refresh_runtime_file()
        self._server_thread = threading.Thread(
            target=self._httpd.serve_forever,
            name="sidecar-http",
            daemon=True,
        )
        self._server_thread.start()
        return self.port

    def stop(self) -> None:
        with self._idle_lock:
            if self._idle_timer is not None:
                self._idle_timer.cancel()
                self._idle_timer = None
        self.terminal_mgr.close_all()
        clear_runtime_info(default_runtime_path(self.config.path), pid=os.getpid())
        self.watcher.stop()
        self.patent_watcher.stop()
        self.coordinator.stop()
        self._diff_pool.shutdown(wait=False, cancel_futures=True)
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
