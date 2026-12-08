"""Standard agent-agnostic MCP Server (Streamable HTTP + Stdio) for Rebuttal Sidecar."""

from __future__ import annotations

import copy
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from config import APP_VERSION
from bilingual_manager import load_bilingual_state, save_bilingual_translations
from demo_workspace import ensure_demo_workspace
from diff_engine import extract_diff_hunks, get_manuscript_diff_tex_path, refresh_diff_tex_only
from docx_engine import export_markdown_to_docx
from patent_manager import ensure_demo_patent
from patent_timeline import collect_all_patent_alerts
from patent_vcs import create_snapshot, list_snapshots
from scanner import list_baselines, read_research_doc, save_research_doc, scan_research_docs
from skills_manager import discover_skills, read_skill_markdown
from todo_manager import compute_rebuttal_linkage

MCP_PROTOCOL_LATEST = "2025-03-26"
MCP_PROTOCOL_SUPPORTED = ("2025-03-26", "2024-11-05")
SERVER_INFO = {
    "name": "rebuttal-sidecar",
    "version": APP_VERSION,
}


def default_runtime_path(config_path: Path | None = None) -> Path:
    if config_path is not None:
        return config_path.parent / "runtime.json"
    base = Path(os.environ.get("APPDATA") or Path.home())
    return base / "RebuttalSidecar" / "runtime.json"


def write_runtime_info(runtime_path: Path, info: dict) -> None:
    runtime_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = runtime_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, runtime_path)


def clear_runtime_info(runtime_path: Path, pid: int | None = None) -> None:
    if not runtime_path.is_file():
        return
    if pid is not None:
        try:
            raw = json.loads(runtime_path.read_text(encoding="utf-8"))
            if raw.get("pid") != pid:
                return
        except (OSError, json.JSONDecodeError):
            pass
    try:
        runtime_path.unlink(missing_ok=True)
    except OSError:
        pass


def _post_jsonrpc(url: str, payload: Any, auth_token: str = "", timeout: float = 20.0) -> tuple[int, Any]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if auth_token:
        headers["Authorization"] = f"Bearer {auth_token}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace").strip()
        if not raw:
            return resp.status, None
        return resp.status, json.loads(raw)


def discover_live_mcp_url(
    runtime_path: Path | None = None,
    timeout: float = 0.35,
) -> tuple[str, str] | None:
    """Return (mcp_url, auth_token) if a running GUI/headless Sidecar responds to ping."""
    path = runtime_path or default_runtime_path()
    if not path.is_file():
        return None
    try:
        info = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    url = str(info.get("mcp_url", "")).strip()
    token = str(info.get("auth_token", "")).strip()
    if not url:
        return None
    try:
        status, body = _post_jsonrpc(
            url,
            {"jsonrpc": "2.0", "id": "__ping__", "method": "ping"},
            auth_token=token,
            timeout=timeout,
        )
        if status == 200 and isinstance(body, dict) and "result" in body:
            return url, token
    except (OSError, urllib.error.URLError, ValueError):
        return None
    return None


def _jsonrpc_ok(req_id: Any, result: Any) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_err(req_id: Any, code: int, message: str, data: Any = None) -> dict:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


def _tool_ok(payload: Any) -> dict:
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, indent=2)
    return {"content": [{"type": "text", "text": text}], "isError": False}


def _tool_err(message: str) -> dict:
    return {"content": [{"type": "text", "text": message}], "isError": True}


def _obj_schema(properties: dict[str, dict], required: list[str] | None = None) -> dict:
    schema: dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }
    if required:
        schema["required"] = required
    return schema


def _str_prop(description: str, enum: list[str] | None = None) -> dict:
    prop: dict[str, Any] = {"type": "string", "description": description}
    if enum:
        prop["enum"] = enum
    return prop


def _bool_prop(description: str) -> dict:
    return {"type": "boolean", "description": description}


def build_connection_info(base_url: str, mcp_cfg: dict, exe_path: str = "") -> dict:
    """Build client-agnostic connection details plus copy-ready JSON and TOML config snippets."""
    mcp_url = f"{base_url.rstrip('/')}/mcp"
    resolved_exe = exe_path or str(Path(sys.executable).resolve())
    is_python_host = Path(resolved_exe).name.lower().startswith("python")
    if is_python_host:
        stdio_cmd = resolved_exe
        stdio_args = [str(Path(__file__).resolve().parent / "main.py"), "--mcp"]
    else:
        stdio_cmd = resolved_exe
        stdio_args = ["--mcp"]

    require_auth = bool(mcp_cfg.get("require_auth"))
    token = str(mcp_cfg.get("auth_token", "")).strip()

    http_entry: dict[str, Any] = {"url": mcp_url}
    if require_auth and token:
        http_entry["headers"] = {"Authorization": f"Bearer {token}"}

    json_http = json.dumps({"mcpServers": {"rebuttal-sidecar": http_entry}}, ensure_ascii=False, indent=2)
    json_stdio = json.dumps(
        {"mcpServers": {"rebuttal-sidecar": {"command": stdio_cmd, "args": stdio_args}}},
        ensure_ascii=False,
        indent=2,
    )

    escaped_cmd = stdio_cmd.replace("\\", "\\\\")
    args_toml = ", ".join(f'"{a.replace(chr(92), chr(92) * 2)}"' for a in stdio_args)
    toml_lines = [
        "[mcp_servers.rebuttal_sidecar]",
        f'url = "{mcp_url}"',
    ]
    if require_auth and token:
        toml_lines.append(f'# Authorization: Bearer {token}')
    toml_lines.extend(
        [
            "",
            "# Or Stdio mode (auto-connects to running desktop app if open):",
            "[mcp_servers.rebuttal_sidecar_stdio]",
            f'command = "{escaped_cmd}"',
            f"args = [{args_toml}]",
        ]
    )

    return {
        "enabled": bool(mcp_cfg.get("enabled", True)),
        "fixed_port": int(mcp_cfg.get("fixed_port", 0) or 0),
        "require_auth": require_auth,
        "auth_token": token,
        "base_url": base_url.rstrip("/"),
        "mcp_url": mcp_url,
        "stdio_command": stdio_cmd,
        "stdio_args": stdio_args,
        "snippets": {
            "json_http": json_http,
            "json_stdio": json_stdio,
            "toml": "\n".join(toml_lines),
        },
        "tools": [
            {"name": spec["name"], "description": spec["description"]}
            for spec in TOOL_DEFINITIONS
        ],
    }


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "get_sidecar_status",
        "description": "Get active workbench (paper/patent), open paper workspace, active manuscript, active patent directory, MCP status, and patent deadline alerts.",
        "inputSchema": _obj_schema({}),
    },
    {
        "name": "list_projects",
        "description": "List saved recent/pinned paper workspaces and patent projects from Rebuttal Sidecar history.",
        "inputSchema": _obj_schema({}),
    },
    {
        "name": "open_project",
        "description": "Open a paper workspace or patent project by path (pass path='demo' to open the built-in sample project). Syncs immediately to the desktop UI.",
        "inputSchema": _obj_schema(
            {
                "kind": _str_prop("Project type to open.", enum=["paper", "patent"]),
                "path": _str_prop("Directory path or 'demo' for the built-in sample project."),
                "name": _str_prop("Optional display title / custom project name."),
                "patent_type": _str_prop("Optional patent type when initializing a new patent.", enum=["invention", "utility_model", "design"]),
            },
            required=["kind", "path"],
        ),
    },
    {
        "name": "list_paper_manuscripts",
        "description": "List LaTeX manuscripts, companion documents (Title Page, Highlights, Translation, etc.), and available Git/archive baselines in the open paper workspace.",
        "inputSchema": _obj_schema(
            {
                "manuscript": _str_prop("Optional manuscript folder name (defaults to currently active manuscript)."),
                "include_all_commits": _bool_prop("Include non-TeX repo commits when listing Git baselines."),
            }
        ),
    },
    {
        "name": "list_review_todos",
        "description": "List reviewer comment Todo items for a manuscript, with optional reviewer/status filters and Diff hunk linkage audit.",
        "inputSchema": _obj_schema(
            {
                "manuscript": _str_prop("Optional manuscript name (defaults to active manuscript)."),
                "reviewer": _str_prop("Optional exact reviewer name filter, e.g. 'Reviewer #1'."),
                "status": _str_prop("Optional status filter.", enum=["pending", "agent_done", "verified"]),
                "include_hunks": {"type": "boolean", "description": "When true, also return parsed diff_hunks (H1, H2, ...) and linkage audit."},
            }
        ),
    },
    {
        "name": "upsert_review_todo",
        "description": "Create or update a reviewer comment Todo item in .rebuttal_todo.json and refresh the UI via SSE. Omit 'id' to create; provide existing 'id' to update.",
        "inputSchema": _obj_schema(
            {
                "manuscript": _str_prop("Optional manuscript name (defaults to active manuscript)."),
                "id": _str_prop("Existing Todo ID (e.g. 'R1-C1') to update, or omit/provide new ID to create."),
                "reviewer": _str_prop("Reviewer label, e.g. 'Reviewer #1'."),
                "summary": _str_prop("Summary of the reviewer comment."),
                "target_location": _str_prop("Target section/line/figure, e.g. 'Section 4.2, Eq. 3'."),
                "status": _str_prop("Todo status.", enum=["pending", "agent_done", "verified"]),
                "response_draft": _str_prop("Drafted rebuttal response text."),
                "linked_hunks": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of latexdiff hunk IDs (e.g. ['H1', 'H3']) implementing this revision.",
                },
            }
        ),
    },
    {
        "name": "delete_review_todo",
        "description": "Delete a reviewer Todo item by ID from .rebuttal_todo.json and refresh the UI.",
        "inputSchema": _obj_schema(
            {
                "id": _str_prop("Todo ID to delete (e.g. 'R1-C2')."),
                "manuscript": _str_prop("Optional manuscript name (defaults to active manuscript)."),
            },
            required=["id"],
        ),
    },
    {
        "name": "link_review_diff_hunks",
        "description": "Bind one or multiple latexdiff revision hunks (H1, H2, ...) to reviewer Todo item(s) in a single atomic call. Optionally refreshes diff.tex against the active baseline first, supports multi-todo batch links, auto-linking newly created orphan hunks after an edit, or filtering hunks by section/text query.",
        "inputSchema": _obj_schema(
            {
                "manuscript": _str_prop("Optional manuscript name (defaults to active manuscript)."),
                "refresh_diff": _bool_prop("When true (default), regenerate diff.tex against active_baseline before resolving hunks so latest disk edits are visible immediately."),
                "todo_id": _str_prop("Single-todo shortcut: target Todo ID (e.g. 'R1-C1'). Omit when passing batch 'links'."),
                "hunk_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Explicit diff hunk IDs (e.g. ['H1', 'H3', 'H4']) to bind to 'todo_id'.",
                },
                "auto_link_orphans": _bool_prop("Single-todo shortcut: when true, automatically bind all unlinked (orphan) diff hunks matching optional filters."),
                "section_filter": _str_prop("Optional case-insensitive substring filter on hunk section (e.g. 'Experiments')."),
                "query": _str_prop("Optional case-insensitive substring filter across hunk added/deleted/section text."),
                "mode": _str_prop("How to update linked_hunks.", enum=["merge", "replace", "remove"]),
                "status": _str_prop("Optional new status for 'todo_id'.", enum=["pending", "agent_done", "verified"]),
                "response_draft": _str_prop("Optional updated rebuttal response draft for 'todo_id'."),
                "target_location": _str_prop("Optional updated target_location for 'todo_id'."),
                "links": {
                    "type": "array",
                    "description": "Batch list of linkage operations for multi-comment revision passes.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "todo_id": {"type": "string"},
                            "hunk_ids": {"type": "array", "items": {"type": "string"}},
                            "auto_link_orphans": {"type": "boolean"},
                            "section_filter": {"type": "string"},
                            "query": {"type": "string"},
                            "mode": {"type": "string", "enum": ["merge", "replace", "remove"]},
                            "status": {"type": "string", "enum": ["pending", "agent_done", "verified"]},
                            "response_draft": {"type": "string"},
                            "target_location": {"type": "string"},
                        },
                        "required": ["todo_id"],
                    },
                },
            }
        ),
    },
    {
        "name": "export_rebuttal_letter",
        "description": "Export the structured reviewer response letter draft in Markdown or LaTeX format.",
        "inputSchema": _obj_schema(
            {
                "manuscript": _str_prop("Optional manuscript name (defaults to active manuscript)."),
                "format": _str_prop("Output format.", enum=["md", "tex"]),
                "include_diff_refs": {"type": "boolean", "description": "Include linked Diff revision excerpts and locations for each comment."},
            }
        ),
    },
    {
        "name": "trigger_latex_compile",
        "description": "Check LaTeX compile status/errors or trigger a sandboxed Clean + Diff compilation for a manuscript or companion .tex file.",
        "inputSchema": _obj_schema(
            {
                "action": _str_prop("'status' reads cached state/errors; 'compile' enqueues compilation.", enum=["status", "compile"]),
                "manuscript": _str_prop("Optional manuscript name (defaults to active manuscript)."),
                "target_tex": _str_prop("Optional companion .tex filename when compiling a companion doc instead of the main manuscript."),
                "engine": _str_prop("Optional engine override.", enum=["auto", "xelatex", "pdflatex", "lualatex"]),
            }
        ),
    },
    {
        "name": "read_research_doc",
        "description": "Read one or all of the three core research documents under docs/ (master_design.md, claims_ledger.md, todo.md) in the open paper workspace.",
        "inputSchema": _obj_schema(
            {
                "key": _str_prop("Target core document key or 'all'.", enum=["all", "master_design", "claims_ledger", "todo"]),
            }
        ),
    },
    {
        "name": "save_research_doc",
        "description": "Write or template-initialize one of the three core research documents under docs/ (master_design.md, claims_ledger.md, todo.md) in Simplified Chinese using canonical Chinese templates (课题主文档 / 5-column 证据台账 / 待办事项与预算排期) and refresh the UI.",
        "inputSchema": _obj_schema(
            {
                "key": _str_prop("Target core document key.", enum=["master_design", "claims_ledger", "todo"]),
                "content": _str_prop("Full Markdown content to write atomically (omit when init_template=true)."),
                "init_template": _bool_prop("Initialize from the canonical starter template if the file does not exist yet."),
            },
            required=["key"],
        ),
    },
    {
        "name": "get_bilingual_segments",
        "description": "Extract ordered English LaTeX segments (title, abstract, headings, paragraphs, float captions) with hashes and translation status for MCP-delegated EN->ZH paper translation.",
        "inputSchema": _obj_schema(
            {
                "manuscript": _str_prop("Optional manuscript name (defaults to active manuscript)."),
                "only_untranslated": _bool_prop("When true, return only 'untranslated' or 'stale' segments."),
                "start": {"type": "integer", "description": "Zero-based pagination offset (default 0)."},
                "limit": {"type": "integer", "description": "Maximum segments to return per call (default 40, max 100)."},
            }
        ),
    },
    {
        "name": "save_bilingual_translation",
        "description": "Save Chinese translations for manuscript segments into .rebuttal_bilingual.json, export standard Chinese Markdown (<entry>_zh.md), and refresh the desktop EN/ZH side-by-side UI.",
        "inputSchema": _obj_schema(
            {
                "manuscript": _str_prop("Optional manuscript name (defaults to active manuscript)."),
                "translations": {
                    "type": "array",
                    "description": "List of {id, zh_text} translations mapped to get_bilingual_segments IDs.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "zh_text": {"type": "string"},
                        },
                        "required": ["id", "zh_text"],
                    },
                },
                "export_markdown": _bool_prop("Whether to regenerate standard Chinese Markdown <entry>_zh.md (default true)."),
            },
            required=["translations"],
        ),
    },
    {
        "name": "audit_paper_insights",
        "description": "Run layer-1 static screening (main-vs-appendix parameter/table consistency, AI-tell buzzwords, preflight checks, and claim_matrix alignment) for the AI agent to verify against LaTeX source. Findings resolved via resolve_insight_finding stay hidden from active_findings.",
        "inputSchema": _obj_schema(
            {
                "manuscript": _str_prop("Optional manuscript name (defaults to active manuscript)."),
                "include_dismissed": _bool_prop("Include already-dismissed findings in the output (default false)."),
            }
        ),
    },
    {
        "name": "resolve_insight_finding",
        "description": "Dismiss a verified false-positive finding (after checking LaTeX source) or restore it into the active AI audit queue (.rebuttal_insights_override.json).",
        "inputSchema": _obj_schema(
            {
                "finding_id": _str_prop("Exact finding ID returned by audit_paper_insights (e.g. 'param:tau', 'table:tab:split_ltt', 'claim:C2')."),
                "action": _str_prop("Action to apply (default 'dismiss').", enum=["dismiss", "restore"]),
                "reason": _str_prop("Concise verification note explaining why this item was dismissed or restored."),
                "manuscript": _str_prop("Optional manuscript name (defaults to active manuscript)."),
            },
            required=["finding_id"],
        ),
    },
    {
        "name": "get_patent_overview",
        "description": "Get active patent metadata, documents, figures, snapshot history, reference numeral check, lifecycle stage, and CNIPA fee schedule.",
        "inputSchema": _obj_schema({}),
    },
    {
        "name": "read_patent_document",
        "description": "Read a .md or .docx patent document (optionally from a historical snapshot revision), returning structured blocks, plain text, Word Track Changes (<w:ins>/<w:del>), and anchored comments.",
        "inputSchema": _obj_schema(
            {
                "rel_path": _str_prop("Relative path inside patent dir, e.g. 'disclosure.md' or 'submissions/交底书_v1.docx'."),
                "rev": _str_prop("Optional Git snapshot commit hash or tag to inspect historical version."),
            }
        ),
    },
    {
        "name": "save_patent_markdown",
        "description": "Write updated Markdown content to a .md file in the active patent directory, re-run reference numeral consistency check, and sync the desktop UI.",
        "inputSchema": _obj_schema(
            {
                "content": _str_prop("Full Markdown content to save."),
                "rel_path": _str_prop("Target .md relative path (defaults to 'disclosure.md')."),
            },
            required=["content"],
        ),
    },
    {
        "name": "diff_patent_documents",
        "description": "Compute structured cross-version or cross-file diff between two patent documents (.md and/or .docx, working tree or snapshot revisions).",
        "inputSchema": _obj_schema(
            {
                "left_rel": _str_prop("Left document relative path (defaults to 'disclosure.md')."),
                "left_rev": _str_prop("Optional Git rev for left document; omit for working tree."),
                "right_rel": _str_prop("Right document relative path (defaults to 'disclosure.md')."),
                "right_rev": _str_prop("Optional Git rev for right document; omit for working tree."),
            }
        ),
    },
    {
        "name": "patent_feedback_manage",
        "description": "Manage patent agent/examiner feedback in the active patent project: list feedback, record raw fuzzy text batches, import comments from a .docx, create/update structured items, or export the clarification/reply sheet.",
        "inputSchema": _obj_schema(
            {
                "action": _str_prop(
                    "Operation to perform.",
                    enum=["list", "add_raw", "import_docx", "upsert_item", "export_reply"],
                ),
                "source_label": _str_prop("For add_raw: label such as '微信-王代理'."),
                "raw_text": _str_prop("For add_raw: unedited fuzzy feedback text."),
                "rel_docx": _str_prop("For import_docx: relative path to .docx file with Word comments."),
                "id": _str_prop("For upsert_item: existing item ID (e.g. 'AG-1') to update, or omit to add new."),
                "source": _str_prop("For upsert_item: 'agent' | 'examiner' | 'internal'.", enum=["agent", "examiner", "internal"]),
                "category": _str_prop("For upsert_item: feedback category.", enum=["claim_scope", "tech_detail", "figure_mark", "novelty_inventive", "clarify_needed"]),
                "status": _str_prop("For upsert_item: resolution status.", enum=["pending", "need_confirm", "revised", "resolved"]),
                "original_fuzzy_note": _str_prop("For upsert_item: verbatim fuzzy quote."),
                "action_plan": _str_prop("For upsert_item: decomposed concrete editing action."),
                "clarification_question": _str_prop("For upsert_item: question to confirm with agent/inventor."),
                "target_section": _str_prop("For upsert_item: affected disclosure section or module numeral."),
                "reply_draft": _str_prop("For upsert_item: response/argument draft."),
            },
            required=["action"],
        ),
    },
    {
        "name": "patent_check_numerals",
        "description": "Verify consistency between declared patent reference numerals (e.g. 101-模块) and disclosure/submission text, flagging missing or undeclared numerals.",
        "inputSchema": _obj_schema({}),
    },
    {
        "name": "patent_snapshot_and_export",
        "description": "Create or list transparent local Git snapshots, or export Markdown disclosure to formatted Chinese A4 Word .docx (with optional snapshot).",
        "inputSchema": _obj_schema(
            {
                "action": _str_prop("Operation to run.", enum=["list_snapshots", "snapshot", "export_docx"]),
                "message": _str_prop("For snapshot: snapshot description message."),
                "tag": _str_prop("For snapshot: optional milestone tag."),
                "source_md": _str_prop("For export_docx: source Markdown path (defaults to 'disclosure.md')."),
                "filename": _str_prop("For export_docx: output .docx filename under submissions/."),
                "snapshot": _bool_prop("For export_docx: also create a snapshot after exporting."),
            },
            required=["action"],
        ),
    },
]

RESOURCE_DEFINITIONS: list[dict[str, str]] = [
    {
        "uri": "sidecar://status",
        "name": "Rebuttal Sidecar Status",
        "description": "Live JSON snapshot of active workbench, paper workspace, active patent, and patent alerts.",
        "mimeType": "application/json",
    },
    {
        "uri": "sidecar://paper/todos",
        "name": "Active Manuscript Reviewer Todos",
        "description": "Live JSON content of .rebuttal_todo.json for the active manuscript.",
        "mimeType": "application/json",
    },
    {
        "uri": "sidecar://patent/overview",
        "name": "Active Patent Overview",
        "description": "Live JSON overview of metadata, documents, figures, numerals, feedback, and fee schedule.",
        "mimeType": "application/json",
    },
]

PAPER_TOOL_NAMES = {
    "list_paper_manuscripts",
    "list_review_todos",
    "upsert_review_todo",
    "delete_review_todo",
    "link_review_diff_hunks",
    "export_rebuttal_letter",
    "trigger_latex_compile",
    "read_research_doc",
    "save_research_doc",
    "get_bilingual_segments",
    "save_bilingual_translation",
    "audit_paper_insights",
    "resolve_insight_finding",
}

PATENT_TOOL_NAMES = {
    "get_patent_overview",
    "read_patent_document",
    "save_patent_markdown",
    "diff_patent_documents",
    "patent_feedback_manage",
    "patent_check_numerals",
    "patent_snapshot_and_export",
}


class McpServer:
    """Protocol handler bridging MCP JSON-RPC requests onto SidecarApp."""

    def __init__(self, app: Any) -> None:
        self.app = app

    def _module_enabled(self, mod: str) -> bool:
        fn = getattr(self.app, "is_module_enabled", None)
        return bool(fn(mod)) if callable(fn) else True

    def _active_tool_definitions(self) -> list[dict[str, Any]]:
        paper_on = self._module_enabled("paper")
        patent_on = self._module_enabled("patent")
        tools: list[dict[str, Any]] = []
        for tool in TOOL_DEFINITIONS:
            name = tool.get("name", "")
            if name in PAPER_TOOL_NAMES and not paper_on:
                continue
            if name in PATENT_TOOL_NAMES and not patent_on:
                continue
            if name == "open_project":
                allowed = [k for k, on in (("paper", paper_on), ("patent", patent_on)) if on]
                cloned = copy.deepcopy(tool)
                cloned["inputSchema"]["properties"]["kind"]["enum"] = allowed
                tools.append(cloned)
            else:
                tools.append(tool)
        return tools

    def _active_resource_definitions(self) -> list[dict[str, Any]]:
        paper_on = self._module_enabled("paper")
        patent_on = self._module_enabled("patent")
        res: list[dict[str, Any]] = []
        for item in RESOURCE_DEFINITIONS:
            uri = item.get("uri", "")
            if uri.startswith("sidecar://paper/") and not paper_on:
                continue
            if uri.startswith("sidecar://patent/") and not patent_on:
                continue
            res.append(item)
        if paper_on:
            for s in discover_skills():
                res.append(
                    {
                        "uri": f"sidecar://skills/{s['name']}",
                        "name": f"Skill: {s['name']}",
                        "description": s["description"],
                        "mimeType": "text/markdown",
                    }
                )
        return res

    def _build_instructions(self) -> str:
        parts = [
            "You are connected to Rebuttal Sidecar (local academic paper lifecycle & patent companion).",
        ]
        if self._module_enabled("paper"):
            parts.append(
                "Paper-lifecycle skills (docs workflow, ideation/intuition, literature/evidence, experiment ledger, "
                "academic writing & appendix hygiene, dual-track pre-submission review, and peer-review rebuttal) are "
                "bundled as MCP prompts (prompts/list, prompts/get) and Markdown resources (sidecar://skills/<name>). "
                "Fetch the relevant skill instructions before planning or modifying paper docs, manuscripts, or rebuttals. "
                "LANGUAGE POLICY: All user-facing research documents (docs/master_design.md 课题主文档, docs/claims_ledger.md 证据台账 with columns '| ID | 结论 | 精确数字 | 数据与记录出处 | 强度 |', docs/todo.md 待办事项与预算排期 with P0-P3 & 已完成实验封板总表, datas/README.md, review reports, and user summaries) MUST be written in Simplified Chinese; only English-venue .tex manuscripts and English submission rebuttal letters use English. "
                "For bilingual EN->ZH manuscript translation, call get_bilingual_segments then save_bilingual_translation. "
                "IMPORTANT: Whenever you edit manuscript .tex files to address reviewer comments, immediately call "
                "link_review_diff_hunks (with refresh_diff=true and auto_link_orphans=true or explicit links/hunk_ids) "
                "so every newly introduced revision across sections is automatically bound to its reviewer Todo item(s)."
            )
        if self._module_enabled("patent"):
            parts.append(
                "Patent workbench tools are active for disclosure.md editing, DOCX bidirectional redline extraction, "
                "feedback decomposition, reference numeral audits, and snapshots."
            )
        return " ".join(parts)

    def _active_prompt_definitions(self) -> list[dict[str, Any]]:
        if not self._module_enabled("paper"):
            return []
        prompts: list[dict[str, Any]] = []
        for s in discover_skills():
            prompts.append(
                {
                    "name": s["name"],
                    "description": s["description"],
                    "arguments": [
                        {
                            "name": "task",
                            "description": "Optional specific research, manuscript, review, or rebuttal context.",
                            "required": False,
                        }
                    ],
                }
            )
        return prompts

    def _get_prompt(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if not self._module_enabled("paper"):
            raise ValueError("论文管理模块当前未启用或未安装")
        skill = read_skill_markdown(name)
        text = skill["content"]
        task = str((arguments or {}).get("task") or "").strip()
        if task:
            text = f"{text.rstrip()}\n\n## Current Task Context\n\n{task}\n"
        return {
            "description": skill["description"],
            "messages": [
                {
                    "role": "user",
                    "content": {"type": "text", "text": text},
                }
            ],
        }

    def handle_jsonrpc(self, raw_payload: Any) -> tuple[Any | None, int]:
        """Process a parsed JSON-RPC object or batch; returns (response_obj_or_None, http_status)."""
        if isinstance(raw_payload, list):
            if not raw_payload:
                return _jsonrpc_err(None, -32600, "Invalid empty JSON-RPC batch"), 400
            replies = []
            for item in raw_payload:
                resp = self._handle_single(item)
                if resp is not None:
                    replies.append(resp)
            return (replies, 200) if replies else (None, 202)

        if not isinstance(raw_payload, dict):
            return _jsonrpc_err(None, -32600, "Invalid JSON-RPC request"), 400

        resp = self._handle_single(raw_payload)
        return (resp, 200) if resp is not None else (None, 202)

    def _handle_single(self, req: Any) -> dict | None:
        if not isinstance(req, dict) or req.get("jsonrpc") != "2.0" or not isinstance(req.get("method"), str):
            req_id = req.get("id") if isinstance(req, dict) else None
            return _jsonrpc_err(req_id, -32600, "Invalid JSON-RPC 2.0 request")

        method = req["method"]
        params = req.get("params") if isinstance(req.get("params"), dict) else {}
        has_id = "id" in req
        req_id = req.get("id")

        if method.startswith("notifications/") or not has_id:
            return None

        try:
            if method == "initialize":
                client_proto = str(params.get("protocolVersion") or MCP_PROTOCOL_LATEST)
                proto = client_proto if client_proto in MCP_PROTOCOL_SUPPORTED else MCP_PROTOCOL_LATEST
                return _jsonrpc_ok(
                    req_id,
                    {
                        "protocolVersion": proto,
                        "capabilities": {
                            "tools": {"listChanged": False},
                            "resources": {"subscribe": False, "listChanged": False},
                            "prompts": {"listChanged": False},
                        },
                        "serverInfo": SERVER_INFO,
                        "instructions": self._build_instructions(),
                    },
                )

            if method == "ping":
                return _jsonrpc_ok(req_id, {})

            if method == "tools/list":
                return _jsonrpc_ok(req_id, {"tools": self._active_tool_definitions()})

            if method == "tools/call":
                name = str(params.get("name", "")).strip()
                args = params.get("arguments")
                if args is None:
                    args = {}
                if not name or not isinstance(args, dict):
                    return _jsonrpc_err(req_id, -32602, "tools/call requires string 'name' and object 'arguments'")
                return _jsonrpc_ok(req_id, self._dispatch_tool(name, args))

            if method == "resources/list":
                return _jsonrpc_ok(req_id, {"resources": self._active_resource_definitions()})

            if method == "resources/read":
                uri = str(params.get("uri", "")).strip()
                return _jsonrpc_ok(req_id, self._read_resource(uri))

            if method == "prompts/list":
                return _jsonrpc_ok(req_id, {"prompts": self._active_prompt_definitions()})

            if method == "prompts/get":
                pname = str(params.get("name", "")).strip()
                pargs = params.get("arguments")
                if pargs is not None and not isinstance(pargs, dict):
                    return _jsonrpc_err(req_id, -32602, "prompts/get 'arguments' must be an object")
                return _jsonrpc_ok(req_id, self._get_prompt(pname, pargs or {}))

            return _jsonrpc_err(req_id, -32601, f"Method not found: {method}")
        except ValueError as exc:
            return _jsonrpc_err(req_id, -32602, str(exc))
        except Exception as exc:
            return _jsonrpc_err(req_id, -32603, f"Internal error: {exc}")

    def _read_resource(self, uri: str) -> dict:
        if uri.startswith("sidecar://skills/"):
            if not self._module_enabled("paper"):
                raise ValueError("论文管理模块当前未启用或未安装")
            skill_name = uri[len("sidecar://skills/"):].strip()
            skill = read_skill_markdown(skill_name)
            return {
                "contents": [
                    {
                        "uri": uri,
                        "mimeType": "text/markdown",
                        "text": skill["content"],
                    }
                ]
            }
        if uri == "sidecar://status":
            data = self._tool_get_sidecar_status({})
        elif uri == "sidecar://paper/todos":
            if not self._module_enabled("paper"):
                raise ValueError("论文返修管理模块当前未启用或未安装")
            data = self._tool_list_review_todos({})
        elif uri == "sidecar://patent/overview":
            if not self._module_enabled("patent"):
                raise ValueError("专利管理模块当前未启用或未安装")
            data = self._tool_get_patent_overview({})
        else:
            raise ValueError(f"Unknown resource URI: {uri}")
        return {
            "contents": [
                {
                    "uri": uri,
                    "mimeType": "application/json",
                    "text": json.dumps(data, ensure_ascii=False, indent=2),
                }
            ]
        }

    def _dispatch_tool(self, name: str, args: dict[str, Any]) -> dict:
        if name in PAPER_TOOL_NAMES and not self._module_enabled("paper"):
            return _tool_err("论文返修管理模块当前未启用或未安装")
        if name in PATENT_TOOL_NAMES and not self._module_enabled("patent"):
            return _tool_err("专利管理模块当前未启用或未安装")
        handlers: dict[str, Callable[[dict[str, Any]], Any]] = {
            "get_sidecar_status": self._tool_get_sidecar_status,
            "list_projects": self._tool_list_projects,
            "open_project": self._tool_open_project,
            "list_paper_manuscripts": self._tool_list_paper_manuscripts,
            "list_review_todos": self._tool_list_review_todos,
            "upsert_review_todo": self._tool_upsert_review_todo,
            "delete_review_todo": self._tool_delete_review_todo,
            "link_review_diff_hunks": self._tool_link_review_diff_hunks,
            "export_rebuttal_letter": self._tool_export_rebuttal_letter,
            "trigger_latex_compile": self._tool_trigger_latex_compile,
            "read_research_doc": self._tool_read_research_doc,
            "save_research_doc": self._tool_save_research_doc,
            "get_bilingual_segments": self._tool_get_bilingual_segments,
            "save_bilingual_translation": self._tool_save_bilingual_translation,
            "audit_paper_insights": self._tool_audit_paper_insights,
            "resolve_insight_finding": self._tool_resolve_insight_finding,
            "get_patent_overview": self._tool_get_patent_overview,
            "read_patent_document": self._tool_read_patent_document,
            "save_patent_markdown": self._tool_save_patent_markdown,
            "diff_patent_documents": self._tool_diff_patent_documents,
            "patent_feedback_manage": self._tool_patent_feedback_manage,
            "patent_check_numerals": self._tool_patent_check_numerals,
            "patent_snapshot_and_export": self._tool_patent_snapshot_and_export,
        }
        fn = handlers.get(name)
        if fn is None:
            return _tool_err(f"Unknown tool: {name}")
        try:
            return _tool_ok(fn(args))
        except (ValueError, KeyError, FileNotFoundError, RuntimeError, OSError) as exc:
            return _tool_err(str(exc))

    def _resolve_manuscript(self, args: dict[str, Any]) -> tuple[str, Path]:
        name = str(args.get("manuscript") or self.app.active_manuscript or "").strip()
        if not name:
            raise ValueError("当前未打开论文稿件，请先调用 open_project 打开论文工作区")
        return name, self.app._manuscript_dir(name)

    def _tool_get_sidecar_status(self, _args: dict[str, Any]) -> dict:
        paper_on = self._module_enabled("paper")
        patent_on = self._module_enabled("patent")
        ws = self.app.get_workspace_payload() if paper_on else {}
        pat = self.app.get_patent_state_payload() if patent_on else {}
        base_url = f"http://127.0.0.1:{self.app.port}" if self.app.port else ""
        features_fn = getattr(self.app, "get_features_payload", None)
        features = features_fn() if callable(features_fn) else {"installed": {"paper": True, "patent": True}, "prefs": {"paper": True, "patent": True}, "enabled": {"paper": True, "patent": True}}
        return {
            "active_workbench": self.app.config.active_workbench,
            "features": features,
            "http_url": base_url,
            "mcp_url": f"{base_url}/mcp" if base_url else "",
            "paper": {
                "project_root": ws.get("project_root", ""),
                "manuscripts_dir": ws.get("manuscripts_dir", ""),
                "git_root": ws.get("git_root", ""),
                "active_manuscript": ws.get("active_manuscript", ""),
                "manuscript_count": len(ws.get("manuscripts") or []),
            },
            "patent": {
                "patent_dir": pat.get("patent_dir", ""),
                "title": (pat.get("meta") or {}).get("title", ""),
                "stage": (pat.get("meta") or {}).get("stage", ""),
                "document_count": len(pat.get("documents") or []),
                "figure_count": len(pat.get("figures") or []),
            },
            "alerts": collect_all_patent_alerts(self.app.config) if patent_on else [],
        }

    def _tool_list_projects(self, _args: dict[str, Any]) -> dict:
        features_fn = getattr(self.app, "get_features_payload", None)
        features = features_fn() if callable(features_fn) else None
        return {
            "paper_workspaces": self.app.config.workspace_history if self._module_enabled("paper") else [],
            "patent_projects": self.app.config.patent_history if self._module_enabled("patent") else [],
            **({"features": features} if features is not None else {}),
        }

    def _tool_open_project(self, args: dict[str, Any]) -> dict:
        kind = str(args.get("kind", "")).strip()
        path_str = str(args.get("path", "")).strip()
        custom_name = str(args.get("name", "")).strip()
        if kind == "paper":
            if not self._module_enabled("paper"):
                raise ValueError("论文返修管理模块当前未启用或未安装")
            if path_str.lower() == "demo":
                path_str = str(ensure_demo_workspace())
            ws = self.app.open_workspace(path_str, custom_name=custom_name)
            return {
                "kind": "paper",
                "project_root": ws.get("project_root", ""),
                "active_manuscript": ws.get("active_manuscript", ""),
                "manuscripts": [m["name"] for m in ws.get("manuscripts", [])],
            }
        if kind == "patent":
            if not self._module_enabled("patent"):
                raise ValueError("专利管理模块当前未启用或未安装")
            if path_str.lower() == "demo":
                path_str = str(ensure_demo_patent(self.app.patent_mgr))
            patent_type = str(args.get("patent_type", "invention")).strip() or "invention"
            pat = self.app.open_patent(path_str, title=custom_name, patent_type=patent_type)
            return {
                "kind": "patent",
                "patent_dir": pat.get("patent_dir", ""),
                "title": (pat.get("meta") or {}).get("title", ""),
                "documents": [d["rel_path"] for d in pat.get("documents", [])],
            }
        raise ValueError("kind must be 'paper' or 'patent'")

    def _tool_list_paper_manuscripts(self, args: dict[str, Any]) -> dict:
        ws_payload = self.app.get_workspace_payload()
        if not ws_payload.get("project_root"):
            raise ValueError("当前未打开论文工作区")
        name = str(args.get("manuscript") or ws_payload.get("active_manuscript") or "").strip()
        baselines: dict[str, Any] = {}
        if name and self.app.workspace is not None:
            include_all = bool(args.get("include_all_commits", False))
            baselines = list_baselines(self.app.workspace, name, include_all_commits=include_all)
        return {
            "project_root": ws_payload.get("project_root", ""),
            "active_manuscript": name,
            "manuscripts": ws_payload.get("manuscripts", []),
            "baselines": baselines,
            "research_docs": ws_payload.get("research_docs", []),
        }

    def _tool_read_research_doc(self, args: dict[str, Any]) -> dict:
        with self.app._state_lock:
            ws = self.app.workspace
        if not ws:
            raise ValueError("当前未打开论文工作区，请先调用 open_project 打开项目目录")
        key = str(args.get("key") or "all").strip()
        if key == "all":
            return {
                "project_root": str(ws.project_root),
                "docs": [read_research_doc(ws.project_root, k) for k in ("master_design", "claims_ledger", "todo")],
            }
        return read_research_doc(ws.project_root, key)

    def _tool_save_research_doc(self, args: dict[str, Any]) -> dict:
        with self.app._state_lock:
            ws = self.app.workspace
        if not ws:
            raise ValueError("当前未打开论文工作区，请先调用 open_project 打开项目目录")
        key = str(args.get("key") or "").strip()
        init_tpl = bool(args.get("init_template", False))
        raw_content = args.get("content") if "content" in args else None
        doc = save_research_doc(
            ws.project_root,
            key,
            content=str(raw_content) if raw_content is not None else None,
            init_template=init_tpl,
        )
        docs_meta = scan_research_docs(ws.project_root)
        with self.app._state_lock:
            self.app.workspace_info["research_docs"] = docs_meta
        self.app.broker.publish("WORKSPACE_UPDATED", self.app.get_workspace_payload())
        return {"doc": doc, "research_docs": docs_meta}

    def _tool_get_bilingual_segments(self, args: dict[str, Any]) -> dict:
        name, mdir = self._resolve_manuscript(args)
        state = load_bilingual_state(mdir)
        segs = list(state["segments"])
        if args.get("only_untranslated"):
            segs = [s for s in segs if s["status"] in ("untranslated", "stale")]
        start = max(0, int(args.get("start") or 0))
        limit = max(1, min(100, int(args.get("limit") or 40)))
        sliced = segs[start : start + limit]
        return {
            "manuscript": name,
            "entry_tex": state["entry_tex"],
            "zh_markdown_rel": state["zh_markdown_rel"],
            "summary": state["summary"],
            "total_filtered": len(segs),
            "start": start,
            "returned": len(sliced),
            "segments": sliced,
        }

    def _tool_save_bilingual_translation(self, args: dict[str, Any]) -> dict:
        name, mdir = self._resolve_manuscript(args)
        translations = args.get("translations")
        if not isinstance(translations, list):
            raise ValueError("translations must be a list of {id, zh_text}")
        export_md = bool(args.get("export_markdown", True))
        state = save_bilingual_translations(mdir, translations, export_markdown=export_md)
        self.app.broker.publish(
            "BILINGUAL_UPDATED",
            {
                "manuscript": name,
                "summary": state["summary"],
                "zh_markdown_exists": state["zh_markdown_exists"],
            },
        )
        return {
            "manuscript": name,
            "updated_ids": state.get("updated_ids", []),
            "zh_markdown_path": state["zh_markdown_path"],
            "zh_markdown_exists": state["zh_markdown_exists"],
            "summary": state["summary"],
        }

    def _tool_audit_paper_insights(self, args: dict[str, Any]) -> dict:
        name, _ = self._resolve_manuscript(args)
        report = self.app.get_paper_insights_report(name)
        ai_audit = dict(report.get("ai_audit") or {})
        if not bool(args.get("include_dismissed", False)):
            ai_audit = {
                "active_findings": ai_audit.get("active_findings", []),
                "counts": ai_audit.get("counts", {}),
            }
        radar = report.get("appendix_radar") or {}
        return {
            "manuscript": name,
            "entry_tex": report.get("entry_tex", ""),
            "preflight": report.get("preflight", []),
            "ai_audit": ai_audit,
            "claim_matrix": report.get("claim_matrix", []),
            "appendix_radar_summary": {
                "main_words": radar.get("main_words", 0),
                "appendix_words": radar.get("appendix_words", 0),
                "param_warnings": radar.get("param_warnings", []),
                "ai_tells": radar.get("ai_tells", []),
            },
            "agent_guidance": "Verify each active finding against the LaTeX source. Fix genuine issues in .tex/.bib/docs, and call resolve_insight_finding(finding_id=..., action='dismiss', reason=...) for verified false positives.",
        }

    def _tool_resolve_insight_finding(self, args: dict[str, Any]) -> dict:
        name, _ = self._resolve_manuscript(args)
        finding_id = str(args.get("finding_id") or "").strip()
        action = str(args.get("action") or "dismiss").strip().lower()
        reason = str(args.get("reason") or "").strip()
        res = self.app.resolve_insight_finding(
            finding_id=finding_id,
            action=action,
            reason=reason,
            manuscript=name,
        )
        return {
            "manuscript": name,
            "finding_id": finding_id,
            "action": action,
            "counts": (res.get("ai_audit") or {}).get("counts", {}),
        }

    def _tool_list_review_todos(self, args: dict[str, Any]) -> dict:
        name, mdir = self._resolve_manuscript(args)
        doc = self.app.todo_mgr.load(mdir)
        all_items = list(doc.get("items", []))
        items = list(all_items)
        rev_filter = str(args.get("reviewer", "")).strip()
        status_filter = str(args.get("status", "")).strip()
        if rev_filter:
            items = [i for i in items if i.get("reviewer") == rev_filter]
        if status_filter:
            items = [i for i in items if i.get("status") == status_filter]
        payload: dict[str, Any] = {
            "manuscript": name,
            "active_baseline": doc.get("active_baseline"),
            "engine": doc.get("engine", "auto"),
            "count": len(items),
            "items": items,
        }
        diff_tex = get_manuscript_diff_tex_path(self.app.workspace, name) if self.app.workspace else None
        hunks = extract_diff_hunks(diff_tex) if diff_tex else []
        linkage = compute_rebuttal_linkage(all_items, hunks)
        payload["linkage_summary"] = linkage["summary"]
        if args.get("include_hunks"):
            payload["diff_hunks"] = [
                {k: v for k, v in h.items() if k not in ("span_start", "span_end", "in_math")}
                for h in hunks
            ]
            payload["linkage"] = linkage
        return payload

    def _tool_upsert_review_todo(self, args: dict[str, Any]) -> dict:
        _, mdir = self._resolve_manuscript(args)
        item_id = str(args.get("id", "")).strip()
        doc = self.app.todo_mgr.load(mdir)
        existing_ids = {i["id"] for i in doc.get("items", [])}
        patch = {
            k: args[k]
            for k in ("reviewer", "summary", "target_location", "status", "response_draft", "linked_hunks")
            if k in args and args[k] is not None
        }
        if item_id and item_id in existing_ids:
            updated = self.app.todo_mgr.update_item(mdir, item_id, patch)
            action = "updated"
        else:
            if item_id:
                patch["id"] = item_id
            updated = self.app.todo_mgr.add_item(mdir, patch)
            action = "created"
        self.app.broker.publish("TODO_UPDATED", updated)
        return {"action": action, "doc": updated}

    def _tool_delete_review_todo(self, args: dict[str, Any]) -> dict:
        _, mdir = self._resolve_manuscript(args)
        item_id = str(args.get("id", "")).strip()
        if not item_id:
            raise ValueError("Missing required parameter: id")
        updated = self.app.todo_mgr.delete_item(mdir, item_id)
        self.app.broker.publish("TODO_UPDATED", updated)
        return {"deleted": item_id, "doc": updated}

    def _tool_link_review_diff_hunks(self, args: dict[str, Any]) -> dict:
        name, mdir = self._resolve_manuscript(args)
        doc = self.app.todo_mgr.load(mdir)
        items_by_id = {item["id"]: item for item in doc.get("items", []) if item.get("id")}

        raw_links = args.get("links")
        if isinstance(raw_links, list) and raw_links:
            ops = [op for op in raw_links if isinstance(op, dict)]
        elif str(args.get("todo_id") or "").strip():
            ops = [
                {
                    k: args[k]
                    for k in (
                        "todo_id",
                        "hunk_ids",
                        "auto_link_orphans",
                        "section_filter",
                        "query",
                        "mode",
                        "status",
                        "response_draft",
                        "target_location",
                    )
                    if k in args
                }
            ]
        else:
            raise ValueError("Provide either 'todo_id' or a non-empty 'links' batch list.")

        if not ops:
            raise ValueError("No valid linkage operations provided.")

        diff_refreshed = False
        refresh_diff = bool(args.get("refresh_diff", True))
        if refresh_diff and self.app.workspace is not None and doc.get("active_baseline"):
            diff_tex = refresh_diff_tex_only(
                self.app.workspace,
                name,
                doc["active_baseline"],
                compiler_settings=self.app.config.compiler,
            )
            diff_refreshed = True
        else:
            diff_tex = get_manuscript_diff_tex_path(self.app.workspace, name) if self.app.workspace else None

        hunks = extract_diff_hunks(diff_tex) if diff_tex and diff_tex.is_file() else []
        valid_hunk_ids = [str(h["id"]) for h in hunks if h.get("id")]
        valid_hunk_set = set(valid_hunk_ids)
        initial_linkage = compute_rebuttal_linkage(doc.get("items", []), hunks)
        claimed_hunks: set[str] = set(initial_linkage["hunk_to_todos"].keys())

        invalid_hunk_ids: list[str] = []
        updated_todos: list[dict[str, Any]] = []

        for op in ops:
            todo_id = str(op.get("todo_id") or "").strip()
            if not todo_id or todo_id not in items_by_id:
                raise ValueError(f"Todo item not found: {todo_id}")

            mode = str(op.get("mode") or "merge").strip().lower()
            if mode not in ("merge", "replace", "remove"):
                mode = "merge"
            sec_filter = str(op.get("section_filter") or "").strip().lower()
            query_text = str(op.get("query") or "").strip().lower()
            auto_orphans = bool(op.get("auto_link_orphans", False))
            explicit_raw = op.get("hunk_ids")
            explicit_list = [str(x).strip() for x in explicit_raw] if isinstance(explicit_raw, list) else []

            matched: list[str] = []
            for hid in explicit_list:
                if not hid:
                    continue
                if valid_hunk_set and hid not in valid_hunk_set:
                    if hid not in invalid_hunk_ids:
                        invalid_hunk_ids.append(hid)
                    continue
                if hid not in matched:
                    matched.append(hid)

            if auto_orphans or ((sec_filter or query_text) and not explicit_list):
                for h in hunks:
                    hid = str(h.get("id") or "")
                    if not hid or hid in matched:
                        continue
                    if auto_orphans and hid in claimed_hunks:
                        continue
                    if sec_filter and sec_filter not in str(h.get("section") or "").lower():
                        continue
                    if query_text:
                        haystack = "\n".join(
                            [
                                str(h.get("section") or ""),
                                str(h.get("added") or ""),
                                str(h.get("deleted") or ""),
                            ]
                        ).lower()
                        if query_text not in haystack:
                            continue
                    matched.append(hid)

            item = items_by_id[todo_id]
            current_links = list(item.get("linked_hunks") or [])
            if mode == "replace":
                new_links = list(dict.fromkeys(matched))
            elif mode == "remove":
                remove_set = set(matched)
                new_links = [hid for hid in current_links if hid not in remove_set]
            else:
                new_links = list(dict.fromkeys([*current_links, *matched]))

            patch: dict[str, Any] = {"linked_hunks": new_links}
            if op.get("status") in ("pending", "agent_done", "verified"):
                patch["status"] = op["status"]
            if op.get("response_draft") is not None:
                patch["response_draft"] = str(op["response_draft"])
            if op.get("target_location") is not None:
                patch["target_location"] = str(op["target_location"])

            updated_doc = self.app.todo_mgr.update_item(mdir, todo_id, patch)
            items_by_id = {it["id"]: it for it in updated_doc.get("items", []) if it.get("id")}
            doc = updated_doc
            if mode == "remove":
                recomputed = compute_rebuttal_linkage(updated_doc.get("items", []), hunks)
                claimed_hunks = set(recomputed["hunk_to_todos"].keys())
            else:
                claimed_hunks.update(new_links)
            updated_todos.append(
                {
                    "todo_id": todo_id,
                    "matched_hunks": matched,
                    "linked_hunks": new_links,
                    "status": items_by_id[todo_id]["status"],
                }
            )

        final_doc = self.app.todo_mgr.load(mdir)
        final_linkage = compute_rebuttal_linkage(final_doc.get("items", []), hunks)
        self.app.broker.publish("TODO_UPDATED", final_doc)
        if diff_refreshed:
            self.app.broker.publish("DIFF_HUNKS_UPDATED", {"manuscript": name})

        return {
            "manuscript": name,
            "diff_refreshed": diff_refreshed,
            "updated_todos": updated_todos,
            "invalid_hunk_ids": invalid_hunk_ids,
            "diff_hunks": [
                {k: v for k, v in h.items() if k not in ("span_start", "span_end", "in_math")}
                for h in hunks
            ],
            "linkage": final_linkage,
        }

    def _tool_export_rebuttal_letter(self, args: dict[str, Any]) -> dict:
        name, mdir = self._resolve_manuscript(args)
        fmt = str(args.get("format", "md")).strip().lower()
        fmt = fmt if fmt in ("md", "tex") else "md"
        include_refs = bool(args.get("include_diff_refs", False))
        diff_tex = get_manuscript_diff_tex_path(self.app.workspace, name) if (include_refs and self.app.workspace) else None
        hunks = extract_diff_hunks(diff_tex) if diff_tex else []
        content = self.app.todo_mgr.export_response_letter(
            mdir,
            fmt=fmt,
            hunks=hunks,
            include_diff_refs=include_refs,
        )
        return {"manuscript": name, "format": fmt, "content": content}

    def _tool_trigger_latex_compile(self, args: dict[str, Any]) -> dict:
        name, _ = self._resolve_manuscript(args)
        action = str(args.get("action", "status")).strip()
        if action == "compile":
            target_tex = str(args.get("target_tex", "")).strip()
            engine = args.get("engine")
            return self.app.trigger_compile(name, engine=engine, target_tex=target_tex)
        return self.app.coordinator.get_status(name, ws=self.app.workspace)

    def _tool_get_patent_overview(self, _args: dict[str, Any]) -> dict:
        pdir = self.app._active_patent_path()
        return self.app.patent_mgr.get_patent_payload(
            pdir,
            advance_days=int(self.app.config.reminders.get("advance_days", 30)),
        )

    def _tool_read_patent_document(self, args: dict[str, Any]) -> dict:
        pdir = self.app._active_patent_path()
        rel = str(args.get("rel_path") or "disclosure.md").strip()
        rev = str(args.get("rev", "")).strip()
        return self.app.patent_mgr.preview_document(pdir, rel, rev)

    def _tool_save_patent_markdown(self, args: dict[str, Any]) -> dict:
        pdir = self.app._active_patent_path()
        rel = str(args.get("rel_path") or "disclosure.md").strip().replace("\\", "/").lstrip("/")
        content = str(args.get("content", ""))
        target = (pdir / rel).resolve()
        if pdir not in target.parents or target.suffix.lower() != ".md":
            raise ValueError("仅支持保存当前专利目录内的 .md 文件")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        doc = self.app.patent_mgr.preview_document(pdir, rel)
        numerals = self.app.patent_mgr.check_reference_numerals(pdir)
        state = self.app.get_patent_state_payload()
        self.app.broker.publish("PATENT_UPDATED", state)
        return {"saved_rel": rel, "document": doc, "numeral_check": numerals}

    def _tool_diff_patent_documents(self, args: dict[str, Any]) -> dict:
        pdir = self.app._active_patent_path()
        left_rel = str(args.get("left_rel") or "disclosure.md").strip()
        left_rev = str(args.get("left_rev") or "").strip()
        right_rel = str(args.get("right_rel") or left_rel).strip()
        right_rev = str(args.get("right_rev") or "").strip()
        return self.app.patent_mgr.diff_documents(pdir, left_rel, left_rev, right_rel, right_rev)

    def _tool_patent_feedback_manage(self, args: dict[str, Any]) -> dict:
        pdir = self.app._active_patent_path()
        action = str(args.get("action", "list")).strip()
        if action == "list":
            meta = self.app.patent_mgr.load_meta(pdir)
            return self.app.patent_mgr.load_feedback(pdir, meta.get("title", ""))
        if action == "add_raw":
            doc = self.app.patent_mgr.add_raw_feedback_batch(
                pdir,
                source_label=str(args.get("source_label", "")),
                raw_text=str(args.get("raw_text", "")),
            )
            self.app.broker.publish("PATENT_UPDATED", self.app.get_patent_state_payload())
            return {"feedback": doc}
        if action == "import_docx":
            rel_docx = str(args.get("rel_docx", "")).strip()
            if not rel_docx:
                raise ValueError("import_docx requires rel_docx")
            res = self.app.patent_mgr.import_docx_comments_to_feedback(pdir, rel_docx)
            self.app.broker.publish("PATENT_UPDATED", self.app.get_patent_state_payload())
            return res
        if action == "upsert_item":
            item_id = str(args.get("id", "")).strip()
            fb = self.app.patent_mgr.load_feedback(pdir)
            existing_ids = {i.get("id") for i in fb.get("items", [])}
            if item_id and item_id in existing_ids:
                doc = self.app.patent_mgr.update_feedback_item(pdir, item_id, args)
                op = "updated"
            else:
                doc = self.app.patent_mgr.add_feedback_item(pdir, args)
                op = "created"
            self.app.broker.publish("PATENT_UPDATED", self.app.get_patent_state_payload())
            return {"action": op, "feedback": doc}
        if action == "export_reply":
            return {"format": "md", "content": self.app.patent_mgr.export_reply_sheet_md(pdir)}
        raise ValueError(f"Unsupported patent_feedback_manage action: {action}")

    def _tool_patent_check_numerals(self, _args: dict[str, Any]) -> dict:
        pdir = self.app._active_patent_path()
        meta = self.app.patent_mgr.load_meta(pdir)
        return {
            "declared_numerals": meta.get("reference_numerals", []),
            "figures": self.app.patent_mgr.scan_figures(pdir, meta),
            "check": self.app.patent_mgr.check_reference_numerals(pdir),
        }

    def _tool_patent_snapshot_and_export(self, args: dict[str, Any]) -> dict:
        pdir = self.app._active_patent_path()
        action = str(args.get("action", "list_snapshots")).strip()
        if action == "list_snapshots":
            return {"snapshots": list_snapshots(pdir)}
        if action == "snapshot":
            msg = str(args.get("message", "")).strip() or "chore(patent): MCP snapshot"
            tag = str(args.get("tag", "")).strip()
            res = create_snapshot(pdir, msg, tag=tag)
            self.app.broker.publish("PATENT_UPDATED", self.app.get_patent_state_payload())
            return {"snapshot": res}
        if action == "export_docx":
            rel_md = str(args.get("source_md") or "disclosure.md").strip()
            src_md = (pdir / rel_md).resolve()
            if not src_md.is_file():
                raise FileNotFoundError(f"未找到 Markdown 源稿: {rel_md}")
            meta = self.app.patent_mgr.load_meta(pdir)
            out_name = str(args.get("filename", "")).strip()
            if not out_name:
                stem = (meta.get("title") or pdir.name).strip()[:40]
                for bad in ("\\", "/", ":", "*", "?", '"', "<", ">", "|"):
                    stem = stem.replace(bad, "_")
                out_name = f"{stem}_交底书.docx"
            if not out_name.lower().endswith(".docx"):
                out_name += ".docx"
            out_path = (pdir / "submissions" / Path(out_name).name).resolve()
            export_markdown_to_docx(src_md.read_text(encoding="utf-8", errors="replace"), pdir, out_path, meta=meta)
            snap = create_snapshot(pdir, f"export: 生成交底书 {out_path.name}") if args.get("snapshot") else None
            self.app.broker.publish("PATENT_UPDATED", self.app.get_patent_state_payload())
            return {"exported_rel": f"submissions/{out_path.name}", "snapshot": snap}
        raise ValueError(f"Unsupported patent_snapshot_and_export action: {action}")


def run_stdio_mcp_server(
    app_factory: Callable[[], Any],
    connect_url: str = "",
    runtime_path: Path | None = None,
    standalone: bool = False,
) -> int:
    """Run MCP JSON-RPC over stdin/stdout, proxying to live desktop app when available."""
    in_buf = getattr(sys.stdin, "buffer", None)
    out_buf = getattr(sys.stdout, "buffer", None)
    if in_buf is None or out_buf is None:
        return 1

    target_url = connect_url.strip()
    target_token = ""
    local_app: Any = None
    local_mcp: McpServer | None = None

    def _get_local_mcp() -> McpServer:
        nonlocal local_app, local_mcp
        if local_mcp is None:
            local_app = app_factory()
            local_mcp = local_app.mcp_server
        return local_mcp

    def _dispatch(payload: Any) -> Any | None:
        nonlocal target_url, target_token
        if not standalone:
            if not target_url:
                live = discover_live_mcp_url(runtime_path=runtime_path)
                if live:
                    target_url, target_token = live
            if target_url:
                try:
                    _, resp_body = _post_jsonrpc(target_url, payload, auth_token=target_token)
                    return resp_body
                except (OSError, urllib.error.URLError, ValueError):
                    target_url = ""
                    target_token = ""
        resp, _ = _get_local_mcp().handle_jsonrpc(payload)
        return resp

    try:
        while True:
            raw_line = in_buf.readline()
            if not raw_line:
                break
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError as exc:
                err = _jsonrpc_err(None, -32700, f"Parse error: {exc}")
                out_buf.write((json.dumps(err, ensure_ascii=False) + "\n").encode("utf-8"))
                out_buf.flush()
                continue

            resp = _dispatch(msg)
            if resp is not None:
                out_buf.write((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
                out_buf.flush()
    finally:
        if local_app is not None:
            local_app.stop()
    return 0
