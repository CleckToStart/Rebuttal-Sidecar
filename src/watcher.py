"""Debounced Watchdog file monitor with optional auto-compile and live Todo sync."""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Callable

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

SOURCE_SUFFIXES = {".tex", ".bib", ".cls", ".sty", ".bst"}
TODO_FILENAME = ".rebuttal_todo.json"
RESEARCH_DOC_FILENAMES = {"master_design.md", "claims_ledger.md", "todo.md"}
IGNORED_DIR_PARTS = {".git", "__pycache__", "_sidecar_cache", "node_modules", ".venv", "latex_templates", "figure_edit", "datas"}


def _fast_should_drop_manuscript(raw_path: str) -> bool:
    """Drop non-source / temp / ignored-directory events before Path.resolve()."""
    if not raw_path or raw_path.endswith(".tmp"):
        return True
    norm = raw_path.replace("\\", "/")
    parts = norm.split("/")
    if any(p in IGNORED_DIR_PARTS for p in parts[:-1]):
        return True
    name = parts[-1]
    if name == TODO_FILENAME:
        return False
    _, ext = os.path.splitext(name)
    return ext.lower() not in SOURCE_SUFFIXES


class _Handler(FileSystemEventHandler):
    def __init__(self, owner: "ManuscriptWatcher") -> None:
        self._owner = owner

    def on_modified(self, event: FileSystemEvent) -> None:
        if not event.is_directory and not _fast_should_drop_manuscript(event.src_path):
            self._owner.handle_path(Path(event.src_path))

    def on_created(self, event: FileSystemEvent) -> None:
        if not event.is_directory and not _fast_should_drop_manuscript(event.src_path):
            self._owner.handle_path(Path(event.src_path))

    def on_moved(self, event: FileSystemEvent) -> None:
        dest = getattr(event, "dest_path", None)
        if not event.is_directory and dest and not _fast_should_drop_manuscript(dest):
            self._owner.handle_path(Path(dest))


class _DocsHandler(FileSystemEventHandler):
    def __init__(self, owner: "ManuscriptWatcher") -> None:
        self._owner = owner

    def on_modified(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._owner.handle_docs_path(Path(event.src_path))

    def on_created(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._owner.handle_docs_path(Path(event.src_path))

    def on_moved(self, event: FileSystemEvent) -> None:
        dest = getattr(event, "dest_path", None)
        if not event.is_directory and dest:
            self._owner.handle_docs_path(Path(dest))


class ManuscriptWatcher:
    """Watches active manuscript sources and .rebuttal_todo.json with debouncing."""

    def __init__(
        self,
        on_auto_compile: Callable[[str], None],
        on_source_dirty: Callable[[str, str], None],
        on_todo_changed: Callable[[str], None],
        was_self_todo_write: Callable[[Path], bool],
        on_research_docs_changed: Callable[[str], None] | None = None,
    ) -> None:
        self._on_auto_compile = on_auto_compile
        self._on_source_dirty = on_source_dirty
        self._on_todo_changed = on_todo_changed
        self._was_self_todo_write = was_self_todo_write
        self._on_research_docs_changed = on_research_docs_changed

        self._lock = threading.Lock()
        self._observer: Observer | None = None
        self._manuscripts_dir: Path | None = None
        self._docs_dir: Path | None = None
        self._active_manuscript: str = ""
        self.auto_compile: bool = False
        self.debounce_ms: int = 800

        self._compile_timer: threading.Timer | None = None
        self._dirty_timer: threading.Timer | None = None
        self._todo_timer: threading.Timer | None = None
        self._docs_timer: threading.Timer | None = None

    def _cancel_timer(self, timer: threading.Timer | None) -> None:
        if timer is not None:
            timer.cancel()

    def configure(
        self,
        manuscripts_dir: Path | None,
        active_manuscript: str,
        auto_compile: bool,
        debounce_ms: int,
        docs_dir: Path | None = None,
    ) -> None:
        need_restart = False
        with self._lock:
            resolved = manuscripts_dir.resolve() if manuscripts_dir else None
            resolved_docs = docs_dir.resolve() if docs_dir else None
            if resolved != self._manuscripts_dir or resolved_docs != self._docs_dir:
                need_restart = True
                self._manuscripts_dir = resolved
                self._docs_dir = resolved_docs
            self._active_manuscript = active_manuscript
            self.auto_compile = bool(auto_compile)
            self.debounce_ms = max(200, int(debounce_ms))
            if not self.auto_compile:
                self._cancel_timer(self._compile_timer)
                self._compile_timer = None

        if need_restart:
            self._restart_observer()

    def update_options(self, auto_compile: bool, debounce_ms: int) -> None:
        with self._lock:
            self.auto_compile = bool(auto_compile)
            self.debounce_ms = max(200, int(debounce_ms))
            if not self.auto_compile:
                self._cancel_timer(self._compile_timer)
                self._compile_timer = None

    def set_active_manuscript(self, manuscript_name: str) -> None:
        with self._lock:
            if manuscript_name != self._active_manuscript:
                self._active_manuscript = manuscript_name
                self._cancel_timer(self._compile_timer)
                self._compile_timer = None

    def _restart_observer(self) -> None:
        if self._observer is not None:
            self._observer.stop()
            self._observer.join(timeout=2)
            self._observer = None

        watch_ms = bool(self._manuscripts_dir and self._manuscripts_dir.is_dir())
        watch_docs = bool(self._docs_dir and self._docs_dir.is_dir() and callable(self._on_research_docs_changed))
        if watch_ms or watch_docs:
            observer = Observer(timeout=0.1)
            if watch_ms:
                observer.schedule(_Handler(self), str(self._manuscripts_dir), recursive=True)
            if watch_docs and self._docs_dir != self._manuscripts_dir:
                observer.schedule(_DocsHandler(self), str(self._docs_dir), recursive=False)
            observer.daemon = True
            observer.start()
            self._observer = observer

    def stop(self) -> None:
        with self._lock:
            self._cancel_timer(self._compile_timer)
            self._cancel_timer(self._dirty_timer)
            self._cancel_timer(self._todo_timer)
            self._cancel_timer(self._docs_timer)
            self._compile_timer = None
            self._dirty_timer = None
            self._todo_timer = None
            self._docs_timer = None
        if self._observer is not None:
            self._observer.stop()
            self._observer.join(timeout=2)
            self._observer = None

    def handle_docs_path(self, raw_path: Path) -> None:
        with self._lock:
            docs_dir = self._docs_dir
            cb = self._on_research_docs_changed
        if not docs_dir or not callable(cb):
            return
        path = raw_path.resolve()
        if path.name.endswith(".tmp") or path.name not in RESEARCH_DOC_FILENAMES or path.parent != docs_dir:
            return
        with self._lock:
            self._cancel_timer(self._docs_timer)
            self._docs_timer = threading.Timer(0.4, cb, args=(path.name,))
            self._docs_timer.daemon = True
            self._docs_timer.start()

    def handle_path(self, raw_path: Path) -> None:
        with self._lock:
            manuscripts_dir = self._manuscripts_dir
            active = self._active_manuscript
            auto_compile = self.auto_compile
            debounce_sec = self.debounce_ms / 1000.0

        if not manuscripts_dir or not active:
            return

        path = raw_path.resolve()
        if path.name.endswith(".tmp"):
            return

        active_dir = (manuscripts_dir / active).resolve()
        todo_path = (active_dir / TODO_FILENAME).resolve()

        if path == todo_path:
            if self._was_self_todo_write(path):
                return
            with self._lock:
                self._cancel_timer(self._todo_timer)
                self._todo_timer = threading.Timer(0.2, self._on_todo_changed, args=(active,))
                self._todo_timer.daemon = True
                self._todo_timer.start()
            return

        in_active_dir = active_dir in path.parents
        is_shared_top = path.parent == manuscripts_dir
        if not (in_active_dir or is_shared_top):
            return

        if path.suffix.lower() not in SOURCE_SUFFIXES:
            return

        with self._lock:
            dirty_delay = min(0.5, max(0.25, debounce_sec * 0.65))
            self._cancel_timer(self._dirty_timer)
            self._dirty_timer = threading.Timer(dirty_delay, self._on_source_dirty, args=(active, path.name))
            self._dirty_timer.daemon = True
            self._dirty_timer.start()

            if auto_compile:
                self._cancel_timer(self._compile_timer)
                self._compile_timer = threading.Timer(debounce_sec, self._on_auto_compile, args=(active,))
                self._compile_timer.daemon = True
                self._compile_timer.start()


PATENT_WATCH_SUFFIXES = {".md", ".docx", ".png", ".jpg", ".jpeg", ".svg", ".webp", ".bmp"}
PATENT_DATA_FILES = {".patent_meta.json", ".patent_feedback.json"}


def _fast_should_drop_patent(raw_path: str) -> bool:
    """Drop Word lock files, temp files, and non-patent suffixes before Path.resolve()."""
    if not raw_path:
        return True
    norm = raw_path.replace("\\", "/")
    parts = norm.split("/")
    if any(p in IGNORED_DIR_PARTS for p in parts[:-1]):
        return True
    name = parts[-1]
    if name.startswith("~$") or name.endswith(".tmp"):
        return True
    if name in PATENT_DATA_FILES:
        return False
    _, ext = os.path.splitext(name)
    return ext.lower() not in PATENT_WATCH_SUFFIXES


class _PatentHandler(FileSystemEventHandler):
    def __init__(self, owner: "PatentWatcher") -> None:
        self._owner = owner

    def on_modified(self, event: FileSystemEvent) -> None:
        if not event.is_directory and not _fast_should_drop_patent(event.src_path):
            self._owner.handle_path(Path(event.src_path))

    def on_created(self, event: FileSystemEvent) -> None:
        if not event.is_directory and not _fast_should_drop_patent(event.src_path):
            self._owner.handle_path(Path(event.src_path))

    def on_moved(self, event: FileSystemEvent) -> None:
        dest = getattr(event, "dest_path", None)
        if not event.is_directory and dest and not _fast_should_drop_patent(dest):
            self._owner.handle_path(Path(dest))


class PatentWatcher:
    """Watches active patent directory for Markdown/Word/figure edits and external JSON sync."""

    def __init__(
        self,
        on_file_changed: Callable[[str], None],
        on_data_changed: Callable[[str], None],
        was_self_write: Callable[[Path], bool],
    ) -> None:
        self._on_file_changed = on_file_changed
        self._on_data_changed = on_data_changed
        self._was_self_write = was_self_write
        self._lock = threading.Lock()
        self._observer: Observer | None = None
        self._patent_dir: Path | None = None
        self._file_timer: threading.Timer | None = None
        self._data_timer: threading.Timer | None = None

    def configure(self, patent_dir: Path | None) -> None:
        with self._lock:
            resolved = patent_dir.resolve() if patent_dir else None
            if resolved == self._patent_dir:
                return
            self._patent_dir = resolved

        if self._observer is not None:
            self._observer.stop()
            self._observer.join(timeout=2)
            self._observer = None

        if resolved and resolved.is_dir():
            observer = Observer(timeout=0.1)
            observer.schedule(_PatentHandler(self), str(resolved), recursive=True)
            observer.daemon = True
            observer.start()
            self._observer = observer

    def stop(self) -> None:
        with self._lock:
            if self._file_timer:
                self._file_timer.cancel()
                self._file_timer = None
            if self._data_timer:
                self._data_timer.cancel()
                self._data_timer = None
        if self._observer is not None:
            self._observer.stop()
            self._observer.join(timeout=2)
            self._observer = None

    def handle_path(self, raw_path: Path) -> None:
        with self._lock:
            patent_dir = self._patent_dir
        if not patent_dir:
            return
        path = raw_path.resolve()
        if ".git" in path.parts or path.name.startswith("~$") or path.name.endswith(".tmp"):
            return

        if path.name in PATENT_DATA_FILES and path.parent == patent_dir:
            if self._was_self_write(path):
                return
            with self._lock:
                if self._data_timer:
                    self._data_timer.cancel()
                self._data_timer = threading.Timer(0.35, self._on_data_changed, args=(path.name,))
                self._data_timer.daemon = True
                self._data_timer.start()
            return

        if path.suffix.lower() in PATENT_WATCH_SUFFIXES:
            with self._lock:
                if self._file_timer:
                    self._file_timer.cancel()
                self._file_timer = threading.Timer(0.6, self._on_file_changed, args=(path.name,))
                self._file_timer.daemon = True
                self._file_timer.start()
