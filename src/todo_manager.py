"""Atomic .rebuttal_todo.json manager and response letter exporter."""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from config import VALID_ENGINES

TODO_FILENAME = ".rebuttal_todo.json"
VALID_STATUSES = ("pending", "agent_done", "verified")
_LATEX_ESCAPE_CHARS = {"_", "%", "&", "#", "$"}


def _escape_latex_text(text: str) -> str:
    """Escape unescaped TeX specials (_, %, &, #, $) while preserving already-escaped sequences."""
    if not text:
        return ""
    out: list[str] = []
    bs_run = 0
    for ch in text:
        if ch == "\\":
            bs_run += 1
            out.append(ch)
            continue
        if ch in _LATEX_ESCAPE_CHARS and bs_run % 2 == 0:
            out.append("\\" + ch)
        else:
            out.append(ch)
        bs_run = 0
    return "".join(out)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _normalize_hunk_ids(raw: object) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for val in raw:
        clean = str(val or "").strip()
        if clean and clean not in seen:
            seen.add(clean)
            out.append(clean)
    return out


def _normalize_item(item: dict) -> dict:
    status = item.get("status", "pending")
    if status not in VALID_STATUSES:
        status = "pending"
    return {
        "id": str(item.get("id", "")).strip(),
        "reviewer": str(item.get("reviewer", "Reviewer #1")).strip() or "Reviewer #1",
        "summary": str(item.get("summary", "")).strip(),
        "target_location": str(item.get("target_location", "")).strip(),
        "status": status,
        "response_draft": str(item.get("response_draft", "")),
        "linked_hunks": _normalize_hunk_ids(item.get("linked_hunks")),
        "updated_at": str(item.get("updated_at") or _utc_now_iso()),
    }


def _next_item_id(reviewer: str, existing_items: list[dict]) -> str:
    existing_ids = {item["id"] for item in existing_items}
    match = re.search(r"(\d+)", reviewer)
    prefix = f"R{match.group(1)}-C" if match else "C"
    idx = 1
    while f"{prefix}{idx}" in existing_ids:
        idx += 1
    return f"{prefix}{idx}"


def compute_rebuttal_linkage(
    items: list[dict],
    hunks: list[dict],
    page_map: dict[str, int] | None = None,
) -> dict:
    """Compute bidirectional coverage audit between review todos and latexdiff hunks."""
    hunk_by_id = {str(h.get("id", "")): h for h in hunks if isinstance(h, dict) and h.get("id")}
    hunk_to_todos: dict[str, list[str]] = {}
    todo_links: dict[str, list[dict]] = {}
    unlinked_revised_todos: list[str] = []
    stale_links: list[dict] = []

    for item in items:
        tid = str(item.get("id", "")).strip()
        resolved: list[dict] = []
        for hid in item.get("linked_hunks") or []:
            h = hunk_by_id.get(hid)
            if h is None:
                stale_links.append({"todo_id": tid, "hunk_id": hid})
                continue
            hunk_to_todos.setdefault(hid, []).append(tid)
            entry = dict(h)
            if page_map and hid in page_map:
                entry["page"] = page_map[hid]
            resolved.append(entry)
        todo_links[tid] = resolved
        if item.get("status") in ("agent_done", "verified") and not resolved:
            unlinked_revised_todos.append(tid)

    orphan_hunks = [str(h["id"]) for h in hunks if str(h.get("id", "")) not in hunk_to_todos]
    return {
        "hunk_to_todos": hunk_to_todos,
        "todo_links": todo_links,
        "unlinked_revised_todos": unlinked_revised_todos,
        "orphan_hunks": orphan_hunks,
        "stale_links": stale_links,
        "summary": {
            "total_hunks": len(hunks),
            "linked_hunks": len(hunk_to_todos),
            "orphan_hunks": len(orphan_hunks),
            "total_todos": len(items),
            "linked_todos": sum(1 for v in todo_links.values() if v),
            "unlinked_revised_todos": len(unlinked_revised_todos),
        },
    }


def _truncate_trace(text: str, limit: int = 140) -> str:
    clean = " ".join(str(text or "").split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1].rstrip() + "…"


class TodoManager:
    """Handles atomic CRUD on per-manuscript .rebuttal_todo.json files."""

    def __init__(self) -> None:
        self._recent_writes: dict[Path, float] = {}

    def was_written_recently(self, file_path: Path, window_sec: float = 0.8) -> bool:
        ts = self._recent_writes.get(file_path.resolve())
        if ts is None:
            return False
        return (time.monotonic() - ts) <= window_sec

    def _default_doc(self, manuscript_dir: Path) -> dict:
        return {
            "manuscript": manuscript_dir.name,
            "active_baseline": None,
            "engine": "auto",
            "items": [],
        }

    def load(self, manuscript_dir: Path) -> dict:
        todo_path = manuscript_dir / TODO_FILENAME
        doc = self._default_doc(manuscript_dir)
        if not todo_path.is_file():
            return doc

        try:
            raw = json.loads(todo_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return doc

        baseline = raw.get("active_baseline")
        if isinstance(baseline, dict) and baseline.get("type") in ("git", "archive") and baseline.get("ref"):
            doc["active_baseline"] = {"type": baseline["type"], "ref": str(baseline["ref"])}

        engine = raw.get("engine", "auto")
        if engine in VALID_ENGINES:
            doc["engine"] = engine

        doc["items"] = [_normalize_item(item) for item in raw.get("items", []) if isinstance(item, dict)]
        return doc

    def save(self, manuscript_dir: Path, data: dict) -> dict:
        todo_path = (manuscript_dir / TODO_FILENAME).resolve()
        tmp_path = todo_path.with_name(f"{TODO_FILENAME}.tmp")

        baseline = data.get("active_baseline")
        if not (isinstance(baseline, dict) and baseline.get("type") in ("git", "archive") and baseline.get("ref")):
            baseline = None

        engine = data.get("engine", "auto")
        if engine not in VALID_ENGINES:
            engine = "auto"

        clean_doc = {
            "manuscript": manuscript_dir.name,
            "active_baseline": baseline,
            "engine": engine,
            "items": [_normalize_item(item) for item in data.get("items", [])],
        }

        self._recent_writes[todo_path] = time.monotonic()
        tmp_path.write_text(json.dumps(clean_doc, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_path, todo_path)
        return clean_doc

    def add_item(self, manuscript_dir: Path, payload: dict) -> dict:
        doc = self.load(manuscript_dir)
        item = _normalize_item(payload)
        if not item["id"]:
            item["id"] = _next_item_id(item["reviewer"], doc["items"])
        elif any(existing["id"] == item["id"] for existing in doc["items"]):
            raise ValueError(f"Duplicate todo id: {item['id']}")
        item["updated_at"] = _utc_now_iso()
        doc["items"].append(item)
        return self.save(manuscript_dir, doc)

    def update_item(self, manuscript_dir: Path, item_id: str, patch: dict) -> dict:
        doc = self.load(manuscript_dir)
        for idx, current in enumerate(doc["items"]):
            if current["id"] == item_id:
                merged = dict(current)
                for key in ("id", "reviewer", "summary", "target_location", "status", "response_draft", "linked_hunks"):
                    if key in patch:
                        merged[key] = patch[key]
                merged["updated_at"] = _utc_now_iso()
                doc["items"][idx] = _normalize_item(merged)
                return self.save(manuscript_dir, doc)
        raise KeyError(f"Todo item not found: {item_id}")

    def delete_item(self, manuscript_dir: Path, item_id: str) -> dict:
        doc = self.load(manuscript_dir)
        remaining = [item for item in doc["items"] if item["id"] != item_id]
        if len(remaining) == len(doc["items"]):
            raise KeyError(f"Todo item not found: {item_id}")
        doc["items"] = remaining
        return self.save(manuscript_dir, doc)

    def set_preferences(
        self,
        manuscript_dir: Path,
        active_baseline: dict | None = ...,
        engine: str | None = None,
    ) -> dict:
        doc = self.load(manuscript_dir)
        if active_baseline is not ...:
            doc["active_baseline"] = active_baseline
        if engine is not None and engine in VALID_ENGINES:
            doc["engine"] = engine
        return self.save(manuscript_dir, doc)

    def export_response_letter(
        self,
        manuscript_dir: Path,
        fmt: str = "md",
        hunks: list[dict] | None = None,
        page_map: dict[str, int] | None = None,
        include_diff_refs: bool = False,
    ) -> str:
        doc = self.load(manuscript_dir)
        grouped: dict[str, list[dict]] = {}
        for item in doc["items"]:
            grouped.setdefault(item["reviewer"], []).append(item)

        linkage = (
            compute_rebuttal_linkage(doc["items"], hunks or [], page_map=page_map)
            if (include_diff_refs and hunks)
            else None
        )

        if fmt == "tex":
            lines = [f"% Response Letter Draft for {doc['manuscript']}"]
            for reviewer, items in grouped.items():
                lines.append(f"\\subsection*{{{_escape_latex_text(reviewer)}}}")
                for item in items:
                    loc_text = _escape_latex_text(item["target_location"])
                    loc = f" ({loc_text})" if loc_text else ""
                    item_id = _escape_latex_text(item["id"])
                    summary = _escape_latex_text(item["summary"])
                    draft = _escape_latex_text(item["response_draft"])
                    lines.append(f"\\paragraph{{[{item_id}] {summary}{loc}}}")
                    lines.append(draft or "% TODO: draft response")
                    linked = (linkage["todo_links"].get(item["id"]) or []) if linkage else []
                    if linked:
                        lines.append("\\begin{quote}\\small")
                        for h in linked:
                            pg = f", Marked PDF p.~{h['page']}" if h.get("page") else ""
                            head = _escape_latex_text(f"[{h['id']}] {h['section']}{pg}")
                            lines.append(f"\\textbf{{Revision Trace {head}:}}\\\\")
                            if h.get("deleted"):
                                lines.append(f"\\textit{{Removed:}} {_escape_latex_text(_truncate_trace(h['deleted']))}\\\\")
                            if h.get("added"):
                                lines.append(f"\\textit{{Revised:}} {_escape_latex_text(_truncate_trace(h['added']))}")
                            lines.append("")
                        lines.append("\\end{quote}")
                    lines.append("")
            return "\n".join(lines).rstrip() + "\n"

        lines = [f"# Response Letter — {doc['manuscript']}", ""]
        for reviewer, items in grouped.items():
            lines.append(f"## {reviewer}")
            lines.append("")
            for item in items:
                loc = f" | Location: `{item['target_location']}`" if item["target_location"] else ""
                lines.append(f"### [{item['id']}] {item['summary']}")
                lines.append(f"- Status: `{item['status']}`{loc}")
                lines.append("")
                lines.append(item["response_draft"] or "_Pending response draft._")
                linked = (linkage["todo_links"].get(item["id"]) or []) if linkage else []
                if linked:
                    lines.append("")
                    for h in linked:
                        pg = f" (Marked PDF p.{h['page']})" if h.get("page") else ""
                        lines.append(f"> **Revision Trace `[{h['id']}]`** — {h['section']}{pg}")
                        if h.get("deleted"):
                            lines.append(f"> - **Removed:** ~~{_truncate_trace(h['deleted'])}~~")
                        if h.get("added"):
                            lines.append(f"> - **Revised:** **{_truncate_trace(h['added'])}**")
                lines.append("")
        return "\n".join(lines).rstrip() + "\n"
