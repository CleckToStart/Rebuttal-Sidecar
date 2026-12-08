"""Tests for standard MCP Server (Streamable HTTP, Stdio, Live Proxy, Paper & Patent tools)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from config import AppConfig
from server import SidecarApp


def _http_json(url: str, payload: dict | list | None = None, method: str = "POST", headers: dict | None = None):
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req_headers = {"Content-Type": "application/json", **(headers or {})}
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    with urllib.request.urlopen(req, timeout=10) as resp:
        raw = resp.read().decode("utf-8")
        return resp.status, (json.loads(raw) if raw.strip() else None)


def _rpc(base_url: str, req_id, method: str, params: dict | None = None, headers: dict | None = None):
    payload: dict = {"jsonrpc": "2.0", "method": method}
    if req_id is not None:
        payload["id"] = req_id
    if params is not None:
        payload["params"] = params
    return _http_json(f"{base_url}/mcp", payload, method="POST", headers=headers)


def _call_tool(base_url: str, req_id: int, name: str, arguments: dict | None = None, headers: dict | None = None) -> dict:
    status, body = _rpc(
        base_url,
        req_id,
        "tools/call",
        {"name": name, "arguments": arguments or {}},
        headers=headers,
    )
    assert status == 200
    result = body["result"]
    assert result["isError"] is False, result
    return json.loads(result["content"][0]["text"])


def test_mcp_protocol_and_all_workbench_tools(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    paper_dir = tmp_path / "paper_repo" / "docs" / "manuscripts" / "alpha"
    paper_dir.mkdir(parents=True)
    (paper_dir / "main.tex").write_text("\\documentclass{article}\n\\begin{document}Hi\\end{document}\n", encoding="utf-8")

    cfg = AppConfig(tmp_path / "cfg.json")
    app = SidecarApp(config=cfg, initial_workspace=str(tmp_path / "paper_repo"))
    port = app.start(port=0)
    base = f"http://127.0.0.1:{port}"

    try:
        # 1. MCP Handshake, notifications, ping, tools/list, resources/list, error codes
        st, init_res = _rpc(base, 1, "initialize", {"protocolVersion": "2025-03-26", "clientInfo": {"name": "pytest"}})
        assert st == 200
        assert init_res["result"]["protocolVersion"] == "2025-03-26"
        assert init_res["result"]["serverInfo"]["name"] == "rebuttal-sidecar"
        assert "sidecar://skills/" in init_res["result"]["instructions"]
        assert "prompts" in init_res["result"]["capabilities"]

        st_notif, notif_res = _rpc(base, None, "notifications/initialized")
        assert st_notif == 202
        assert notif_res is None

        _, ping_res = _rpc(base, 2, "ping")
        assert ping_res["result"] == {}

        _, tools_res = _rpc(base, 3, "tools/list")
        tool_names = {t["name"] for t in tools_res["result"]["tools"]}
        assert len(tool_names) == 23
        assert {
            "get_sidecar_status",
            "read_research_doc",
            "save_research_doc",
            "get_bilingual_segments",
            "save_bilingual_translation",
            "upsert_review_todo",
            "link_review_diff_hunks",
            "audit_paper_insights",
            "resolve_insight_finding",
            "save_patent_markdown",
            "patent_feedback_manage",
        } <= tool_names

        _, res_list = _rpc(base, 4, "resources/list")
        uris = {r["uri"] for r in res_list["result"]["resources"]}
        assert {
            "sidecar://status",
            "sidecar://paper/todos",
            "sidecar://patent/overview",
            "sidecar://skills/research-docs-workflow",
            "sidecar://skills/academic-paper-writing",
        } <= uris

        _, res_skill = _rpc(base, 40, "resources/read", {"uri": "sidecar://skills/academic-paper-writing"})
        assert "Appendix Hygiene" in res_skill["result"]["contents"][0]["text"]
        assert res_skill["result"]["contents"][0]["mimeType"] == "text/markdown"

        _, prompts_res = _rpc(base, 41, "prompts/list")
        prompt_names = {p["name"] for p in prompts_res["result"]["prompts"]}
        assert len(prompt_names) == 7
        assert "paper-rebuttal-workflow" in prompt_names

        _, got_prompt = _rpc(
            base,
            42,
            "prompts/get",
            {"name": "paper-rebuttal-workflow", "arguments": {"task": "Handle R1 appendix weight objection"}},
        )
        prompt_text = got_prompt["result"]["messages"][0]["content"]["text"]
        assert "Fix-and-Recenter" in prompt_text
        assert "Handle R1 appendix weight objection" in prompt_text

        _, bad_method = _rpc(base, 5, "unknown/method")
        assert bad_method["error"]["code"] == -32601

        # 2. Paper Rebuttal workflow via MCP
        status_payload = _call_tool(base, 6, "get_sidecar_status")
        assert status_payload["paper"]["active_manuscript"] == "alpha"

        ms_info = _call_tool(base, 7, "list_paper_manuscripts")
        assert [m["name"] for m in ms_info["manuscripts"]] == ["alpha"]

        saved_doc = _call_tool(base, 70, "save_research_doc", {"key": "claims_ledger", "init_template": True})
        assert saved_doc["doc"]["exists"] is True
        all_docs = _call_tool(base, 71, "read_research_doc", {"key": "all"})
        assert any(d["key"] == "claims_ledger" and d["exists"] for d in all_docs["docs"])

        created = _call_tool(
            base,
            8,
            "upsert_review_todo",
            {
                "reviewer": "Reviewer #1",
                "summary": "Clarify convergence bound",
                "target_location": "Theorem 2",
                "status": "agent_done",
                "response_draft": "Added formal proof in Appendix A.",
            },
        )
        assert created["action"] == "created"
        todo_id = created["doc"]["items"][0]["id"]

        todos = _call_tool(base, 9, "list_review_todos", {"status": "agent_done"})
        assert todos["count"] == 1

        letter = _call_tool(base, 10, "export_rebuttal_letter", {"format": "md"})
        assert "Clarify convergence bound" in letter["content"]

        compile_status = _call_tool(base, 11, "trigger_latex_compile", {"action": "status"})
        assert compile_status["manuscript"] == "alpha"

        deleted = _call_tool(base, 12, "delete_review_todo", {"id": todo_id})
        assert deleted["deleted"] == todo_id
        assert deleted["doc"]["items"] == []

        # 3. Patent Management workflow via MCP
        opened_pat = _call_tool(base, 13, "open_project", {"kind": "patent", "path": "demo"})
        assert "disclosure.md" in opened_pat["documents"]

        projects = _call_tool(base, 14, "list_projects")
        assert len(projects["paper_workspaces"]) >= 1
        assert len(projects["patent_projects"]) >= 1

        overview = _call_tool(base, 15, "get_patent_overview")
        assert overview["meta"]["patent_type"] == "invention"

        doc_before = _call_tool(base, 16, "read_patent_document", {"rel_path": "disclosure.md"})
        saved_md = _call_tool(
            base,
            17,
            "save_patent_markdown",
            {
                "rel_path": "disclosure.md",
                "content": doc_before["raw_markdown"] + "\n\n补充实施例：采用阈值0.55过滤低置信路径。\n",
            },
        )
        assert "numeral_check" in saved_md

        diff_out = _call_tool(
            base,
            18,
            "diff_patent_documents",
            {"left_rel": "disclosure.md", "left_rev": "v1-交底初稿", "right_rel": "disclosure.md"},
        )
        assert diff_out["summary"]["added"] >= 1 or diff_out["summary"]["changed"] >= 1

        fb_raw = _call_tool(
            base,
            19,
            "patent_feedback_manage",
            {"action": "add_raw", "source_label": "微信-代理师", "raw_text": "实施例需要补全具体阈值参数"},
        )
        assert len(fb_raw["feedback"]["raw_batches"]) >= 2

        fb_item = _call_tool(
            base,
            20,
            "patent_feedback_manage",
            {
                "action": "upsert_item",
                "source": "agent",
                "original_fuzzy_note": "保护范围再收窄一点",
                "action_plan": "在从权补充 0.55 参数下限",
                "status": "need_confirm",
            },
        )
        assert fb_item["action"] == "created"

        num_res = _call_tool(base, 21, "patent_check_numerals")
        assert len(num_res["declared_numerals"]) >= 1

        snap_res = _call_tool(base, 22, "patent_snapshot_and_export", {"action": "snapshot", "message": "mcp milestone"})
        assert snap_res["snapshot"]["created_new"] is True

        export_res = _call_tool(
            base,
            23,
            "patent_snapshot_and_export",
            {"action": "export_docx", "filename": "mcp_export.docx", "snapshot": False},
        )
        assert export_res["exported_rel"] == "submissions/mcp_export.docx"

        _, status_resource = _rpc(base, 24, "resources/read", {"uri": "sidecar://status"})
        parsed_res = json.loads(status_resource["result"]["contents"][0]["text"])
        assert parsed_res["patent"]["patent_dir"]

        # 4. Security: Foreign Origin rejection and optional Bearer auth
        with pytest.raises(urllib.error.HTTPError) as exc_origin:
            _rpc(base, 25, "ping", headers={"Origin": "https://evil.example"})
        assert exc_origin.value.code == 403

        st_cfg, cfg_info = _http_json(
            f"{base}/api/mcp/settings",
            {"require_auth": True},
            method="PUT",
        )
        assert st_cfg == 200
        token = cfg_info["auth_token"]
        assert token

        with pytest.raises(urllib.error.HTTPError) as exc_unauth:
            _rpc(base, 26, "ping")
        assert exc_unauth.value.code == 401

        st_auth, auth_ping = _rpc(base, 27, "ping", headers={"Authorization": f"Bearer {token}"})
        assert st_auth == 200
        assert auth_ping["result"] == {}
    finally:
        app.stop()


def test_mcp_stdio_standalone_and_live_proxy(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    main_py = repo_root / "src" / "main.py"

    env = dict(os.environ)
    env["APPDATA"] = str(tmp_path / "appdata")
    env["LOCALAPPDATA"] = str(tmp_path / "local")
    env["PYTHONUTF8"] = "1"

    # 1. Standalone stdio round-trip (UTF-8 Chinese, zero stray stdout noise)
    proc = subprocess.Popen(
        [sys.executable, str(main_py), "--mcp", "--standalone"],
        cwd=str(repo_root),
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        assert proc.stdin is not None and proc.stdout is not None
        msgs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "open_project", "arguments": {"kind": "patent", "path": "demo", "name": "中文代理测试专利"}}},
        ]
        for m in msgs:
            proc.stdin.write((json.dumps(m, ensure_ascii=False) + "\n").encode("utf-8"))
        proc.stdin.close()

        lines = [line.decode("utf-8").strip() for line in proc.stdout.readlines() if line.strip()]
        assert len(lines) == 3
        r_init, r_list, r_open = (json.loads(line) for line in lines)
        assert r_init["result"]["serverInfo"]["name"] == "rebuttal-sidecar"
        assert len(r_list["result"]["tools"]) == 23
        open_data = json.loads(r_open["result"]["content"][0]["text"])
        assert open_data["kind"] == "patent"
        proc.wait(timeout=10)
        assert proc.returncode == 0
    finally:
        if proc.poll() is None:
            proc.kill()

    # 2. Live GUI Proxy mode (--mcp --connect-url) mutates live SidecarApp state
    paper_dir = tmp_path / "ws" / "docs" / "manuscripts" / "proxy_paper"
    paper_dir.mkdir(parents=True)
    (paper_dir / "main.tex").write_text("\\documentclass{article}\n\\begin{document}P\\end{document}\n", encoding="utf-8")

    cfg = AppConfig(tmp_path / "proxy_cfg.json")
    live_app = SidecarApp(config=cfg, initial_workspace=str(tmp_path / "ws"))
    port = live_app.start(port=0)
    try:
        proxy_proc = subprocess.Popen(
            [sys.executable, str(main_py), "--mcp", "--connect-url", f"http://127.0.0.1:{port}/mcp"],
            cwd=str(repo_root),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        assert proxy_proc.stdin is not None and proxy_proc.stdout is not None
        req = {
            "jsonrpc": "2.0",
            "id": 99,
            "method": "tools/call",
            "params": {
                "name": "upsert_review_todo",
                "arguments": {"reviewer": "Reviewer #2", "summary": "Synced via live proxy", "status": "verified"},
            },
        }
        proxy_proc.stdin.write((json.dumps(req, ensure_ascii=False) + "\n").encode("utf-8"))
        proxy_proc.stdin.close()
        out_line = proxy_proc.stdout.readline().decode("utf-8").strip()
        resp = json.loads(out_line)
        assert resp["id"] == 99
        assert live_app.todo_mgr.load(paper_dir)["items"][0]["summary"] == "Synced via live proxy"
        proxy_proc.wait(timeout=10)
    finally:
        live_app.stop()
