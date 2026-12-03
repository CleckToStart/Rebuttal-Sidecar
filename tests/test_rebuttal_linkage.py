"""Tests for latexdiff hunk extraction, [R1-C1] PDF tag annotation, linkage audit, and bundle export."""

from __future__ import annotations

import json
import subprocess
import urllib.request
from pathlib import Path

from config import AppConfig
from diff_engine import annotate_diff_tex_with_tags, extract_diff_hunks
from proc_utils import check_toolchain, run_cmd
from server import SidecarApp
from todo_manager import TodoManager, compute_rebuttal_linkage


def test_extract_diff_hunks_and_rebuttal_tag_annotation(tmp_path: Path) -> None:
    diff_tex = tmp_path / "diff.tex"
    sample = (
        "\\documentclass{article}\n"
        "\\begin{document}\n"
        "\\section{Introduction}\n"
        "We \\DIFdel{used a fixed} \\DIFadd{adopt an adaptive gate (50\\% faster)} threshold.\n"
        "\\subsection{Method Analysis}\n"
        "\\begin{equation}\n"
        "y = \\DIFadd{w_i x_i}\n"
        "\\end{equation}\n"
        "New closing remark: \\DIFadd{all baselines match section_one_a}.\n"
        "\\end{document}\n"
    )
    diff_tex.write_text(sample, encoding="utf-8")

    hunks = extract_diff_hunks(diff_tex)
    assert len(hunks) == 3

    assert hunks[0]["id"] == "H1"
    assert hunks[0]["kind"] == "replace"
    assert "Section: Introduction" in hunks[0]["section"]
    assert "used a fixed" in hunks[0]["deleted"]
    assert "adaptive gate (50% faster)" in hunks[0]["added"]
    assert hunks[0]["in_math"] is False

    assert hunks[1]["id"] == "H2"
    assert hunks[1]["in_math"] is True

    assert hunks[2]["id"] == "H3"
    assert hunks[2]["kind"] == "add"
    assert "Subsection: Method Analysis" in hunks[2]["section"]
    assert hunks[2]["in_math"] is False

    annotated = annotate_diff_tex_with_tags(sample, hunks, {"H1": ["R1-C1", "R2-C2"], "H2": ["R1-C2"], "H3": ["R1-C3"]})
    assert "\\providecommand{\\RebuttalTag}" in annotated
    assert "\\protect\\RebuttalTag{R1-C1,R2-C2}" in annotated
    assert "\\protect\\RebuttalTag{R1-C3}" in annotated
    # H2 is inside an equation environment and must NOT inject textsuperscript tags into math mode
    assert "\\protect\\RebuttalTag{R1-C2}" not in annotated


def test_linkage_audit_and_traceable_response_letter_export(tmp_path: Path) -> None:
    mgr = TodoManager()
    mgr.add_item(
        tmp_path,
        {
            "id": "R1-C1",
            "reviewer": "Reviewer #1",
            "summary": "Clarify threshold with 50% benchmark gain",
            "target_location": "sections/01_intro.tex",
            "status": "agent_done",
            "response_draft": "Revised in Section 1.",
            "linked_hunks": ["H1"],
        },
    )
    mgr.add_item(
        tmp_path,
        {
            "id": "R1-C2",
            "reviewer": "Reviewer #1",
            "summary": "Add ablation",
            "status": "verified",
            "response_draft": "Claimed fixed.",
            "linked_hunks": ["H999"],
        },
    )

    doc = mgr.load(tmp_path)
    assert doc["items"][0]["linked_hunks"] == ["H1"]

    hunks = [
        {"id": "H1", "section": "Section: Introduction", "kind": "replace", "deleted": "old_text", "added": "50% new_text & fast"},
        {"id": "H2", "section": "Section: Conclusion", "kind": "add", "deleted": "", "added": "extra remark"},
    ]
    linkage = compute_rebuttal_linkage(doc["items"], hunks, page_map={"H1": 3})
    assert linkage["orphan_hunks"] == ["H2"]
    assert linkage["unlinked_revised_todos"] == ["R1-C2"]
    assert linkage["stale_links"] == [{"todo_id": "R1-C2", "hunk_id": "H999"}]

    md = mgr.export_response_letter(tmp_path, fmt="md", hunks=hunks, page_map={"H1": 3}, include_diff_refs=True)
    assert "Revision Trace `[H1]`" in md
    assert "Marked PDF p.3" in md
    assert "~~old_text~~" in md

    tex = mgr.export_response_letter(tmp_path, fmt="tex", hunks=hunks, page_map={"H1": 3}, include_diff_refs=True)
    assert "\\begin{quote}\\small" in tex
    assert "Revision Trace [H1] Section: Introduction, Marked PDF p.~3" in tex
    assert "50\\% new\\_text \\& fast" in tex


def test_http_diff_hunks_paper_exports_and_mcp_linkage(tmp_path: Path, monkeypatch) -> None:
    tools = check_toolchain()["tools"]
    if not tools["pdflatex"]["available"]:
        return

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))

    run_cmd(["git", "init"], cwd=tmp_path)
    run_cmd(["git", "config", "user.name", "Test User"], cwd=tmp_path)
    run_cmd(["git", "config", "user.email", "test@example.com"], cwd=tmp_path)

    paper = tmp_path / "docs" / "manuscripts" / "link_demo"
    paper.mkdir(parents=True)
    main_tex = paper / "main.tex"
    main_tex.write_text(
        "\\documentclass{article}\n"
        "\\begin{document}\n"
        "\\section{Introduction}\n"
        "Original baseline sentence for peer review comparison.\n"
        "\\end{document}\n",
        encoding="utf-8",
    )
    run_cmd(["git", "add", "."], cwd=tmp_path)
    run_cmd(["git", "commit", "-m", "v1-initial"], cwd=tmp_path)
    run_cmd(["git", "tag", "v1"], cwd=tmp_path)

    main_tex.write_text(
        "\\documentclass{article}\n"
        "\\begin{document}\n"
        "\\section{Introduction}\n"
        "Updated manuscript sentence with adaptive gating mechanism for peer review comparison.\n"
        "\\end{document}\n",
        encoding="utf-8",
    )

    cfg = AppConfig(tmp_path / "cfg_link.json")
    app = SidecarApp(config=cfg, initial_workspace=str(tmp_path), enable_watchers=False)
    app.todo_mgr.set_preferences(paper, active_baseline={"type": "git", "ref": "v1"}, engine="pdflatex")
    port = app.start(port=0)
    base = f"http://127.0.0.1:{port}"

    def _req(method: str, path: str, body: dict | None = None) -> dict:
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(f"{base}{path}", data=data, headers=headers, method=method)
        return json.loads(urllib.request.urlopen(req, timeout=30).read().decode("utf-8"))

    try:
        # 1. Trigger compile directly via run_compile_job so test is deterministic before calling HTTP/MCP
        from diff_engine import run_compile_job

        res_job = run_compile_job(
            ws=app.workspace,
            manuscript_name="link_demo",
            baseline={"type": "git", "ref": "v1"},
            preferred_engine="pdflatex",
            compiler_settings={"recipe": "engine_only", "compile_timeout": 120},
        )
        assert Path(res_job["diff_tex"]).is_file()

        # 2. Fetch extracted hunks via HTTP
        hunks_res = _req("GET", "/api/diff/hunks?manuscript=link_demo")
        assert hunks_res["has_diff_tex"] is True
        assert len(hunks_res["hunks"]) >= 1
        first_hid = hunks_res["hunks"][0]["id"]

        # 3. Bind hunk via MCP tool upsert_review_todo and verify list_review_todos(include_hunks=True)
        mcp_upsert = _req(
            "POST",
            "/mcp",
            {
                "jsonrpc": "2.0",
                "id": 10,
                "method": "tools/call",
                "params": {
                    "name": "upsert_review_todo",
                    "arguments": {
                        "manuscript": "link_demo",
                        "reviewer": "Reviewer #1",
                        "summary": "Explain gating",
                        "status": "agent_done",
                        "response_draft": "Added adaptive gating explanation.",
                        "linked_hunks": [first_hid],
                    },
                },
            },
        )
        assert "R1-C1" in json.dumps(mcp_upsert)

        mcp_list = _req(
            "POST",
            "/mcp",
            {
                "jsonrpc": "2.0",
                "id": 11,
                "method": "tools/call",
                "params": {
                    "name": "list_review_todos",
                    "arguments": {"manuscript": "link_demo", "include_hunks": True},
                },
            },
        )
        list_payload = json.loads(mcp_list["result"]["content"][0]["text"])
        assert list_payload["linkage"]["summary"]["linked_hunks"] >= 1

        # 4. Export annotated diff_pdf ([R1-C1] tags compiled cleanly into PDF!), diff_tex, and bundle
        export_dir = tmp_path / "ExportedArtifacts"
        pdf_out = _req(
            "POST",
            "/api/pdf/export",
            {
                "manuscript": "link_demo",
                "kind": "diff_pdf",
                "annotate_tags": True,
                "output_path": str(export_dir / "paper_tagged"),
            },
        )
        assert pdf_out["cancelled"] is False
        assert Path(pdf_out["exported_path"]).is_file()

        tex_out = _req(
            "POST",
            "/api/pdf/export",
            {
                "manuscript": "link_demo",
                "kind": "diff_tex",
                "annotate_tags": True,
                "output_path": str(export_dir / "paper_diff"),
            },
        )
        tex_text = Path(tex_out["exported_path"]).read_text(encoding="utf-8")
        assert "\\RebuttalTag{R1-C1}" in tex_text

        bundle_out = _req(
            "POST",
            "/api/pdf/export",
            {
                "manuscript": "link_demo",
                "kind": "bundle",
                "annotate_tags": True,
                "letter_format": "tex",
                "include_diff_refs": True,
                "page_map": {first_hid: 1},
                "output_path": str(export_dir / "BundleDir"),
            },
        )
        bdir = Path(bundle_out["exported_path"])
        assert (bdir / "link_demo_marked.pdf").is_file()
        assert (bdir / "link_demo_clean.pdf").is_file()
        assert (bdir / "link_demo_diff.tex").is_file()
        assert (bdir / "response_letter_link_demo.tex").is_file()
        assert (bdir / "revision_trace_map.json").is_file()
        letter_tex = (bdir / "response_letter_link_demo.tex").read_text(encoding="utf-8")
        assert "Revision Trace" in letter_tex and "Marked PDF p.~1" in letter_tex

        # 5. Cancellation via save_dialog_fn returns cancelled=True cleanly
        app.save_dialog_fn = lambda **kwargs: None
        cancel_res = _req("POST", "/api/pdf/export", {"manuscript": "link_demo", "kind": "clean_pdf", "pick_save_path": True})
        assert cancel_res == {"cancelled": True}
    finally:
        app.stop()


def test_mcp_link_review_diff_hunks_multi_hunk_and_refresh(tmp_path: Path) -> None:
    paper = tmp_path / "manuscripts" / "auto_link_demo"
    paper.mkdir(parents=True)
    main_tex = paper / "main.tex"
    main_tex.write_text(
        "\\documentclass{article}\n"
        "\\begin{document}\n"
        "\\section{Introduction}\n"
        "Original baseline framing.\n"
        "\\section{Method}\n"
        "Original gating rule.\n"
        "\\section{Experiments}\n"
        "Original accuracy is 85.\n"
        "\\end{document}\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "v1"], cwd=tmp_path, check=True)
    subprocess.run(["git", "tag", "v1"], cwd=tmp_path, check=True)

    # First edit pass spanning Introduction & Method (for R1-C1)
    main_tex.write_text(
        "\\documentclass{article}\n"
        "\\begin{document}\n"
        "\\section{Introduction}\n"
        "Original baseline framing. Clarified convergence motivation per reviewer feedback.\n"
        "\\section{Method}\n"
        "Enhanced gating rule with explicit temperature schedule.\n"
        "\\section{Experiments}\n"
        "Original accuracy is 85.\n"
        "\\end{document}\n",
        encoding="utf-8",
    )

    cfg = AppConfig(tmp_path / "cfg_autolink.json")
    app = SidecarApp(config=cfg, initial_workspace=str(tmp_path), enable_watchers=False)
    app.todo_mgr.set_preferences(paper, active_baseline={"type": "git", "ref": "v1"}, engine="pdflatex")
    app.todo_mgr.add_item(paper, {"id": "R1-C1", "reviewer": "Reviewer #1", "summary": "Clarify motivation & gating", "status": "pending"})
    app.todo_mgr.add_item(paper, {"id": "R2-C1", "reviewer": "Reviewer #2", "summary": "Add extra experiment numbers", "status": "pending"})
    port = app.start(port=0)
    base = f"http://127.0.0.1:{port}"

    def _rpc(method: str, params: dict) -> dict:
        req = urllib.request.Request(
            f"{base}/mcp",
            data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        return json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8"))["result"]

    try:
        # 1. Single-todo auto_link_orphans with refresh_diff=True (no LaTeX PDF compile needed!)
        r1 = _rpc(
            "tools/call",
            {
                "name": "link_review_diff_hunks",
                "arguments": {
                    "manuscript": "auto_link_demo",
                    "refresh_diff": True,
                    "todo_id": "R1-C1",
                    "auto_link_orphans": True,
                    "status": "agent_done",
                    "response_draft": "Updated Introduction and Method.",
                },
            },
        )
        assert r1.get("isError") is False
        p1 = json.loads(r1["content"][0]["text"])
        assert p1["diff_refreshed"] is True
        r1_hunks = p1["updated_todos"][0]["linked_hunks"]
        assert len(r1_hunks) >= 2
        assert p1["linkage"]["summary"]["orphan_hunks"] == 0

        # 2. Second edit pass modifies Experiments (for R2-C1), test section_filter + batch merge + invalid hunk reporting
        main_tex.write_text(
            main_tex.read_text(encoding="utf-8").replace(
                "Original accuracy is 85.",
                "Updated accuracy is 92.4 across all five seeds.",
            ),
            encoding="utf-8",
        )
        r2 = _rpc(
            "tools/call",
            {
                "name": "link_review_diff_hunks",
                "arguments": {
                    "manuscript": "auto_link_demo",
                    "refresh_diff": True,
                    "links": [
                        {
                            "todo_id": "R2-C1",
                            "section_filter": "Experiments",
                            "query": "92.4",
                            "status": "agent_done",
                        },
                        {
                            "todo_id": "R1-C1",
                            "hunk_ids": ["H999"],
                            "mode": "merge",
                        },
                    ],
                },
            },
        )
        assert r2.get("isError") is False
        p2 = json.loads(r2["content"][0]["text"])
        assert "H999" in p2["invalid_hunk_ids"]
        r2_entry = next(u for u in p2["updated_todos"] if u["todo_id"] == "R2-C1")
        assert len(r2_entry["linked_hunks"]) >= 1
        r1_entry = next(u for u in p2["updated_todos"] if u["todo_id"] == "R1-C1")
        assert r1_entry["linked_hunks"] == r1_hunks  # merge preserved prior links without adding H999

        # 3. Verify mode="remove" cleanly unbinds specific hunk(s)
        r3 = _rpc(
            "tools/call",
            {
                "name": "link_review_diff_hunks",
                "arguments": {
                    "manuscript": "auto_link_demo",
                    "refresh_diff": False,
                    "todo_id": "R2-C1",
                    "hunk_ids": r2_entry["linked_hunks"],
                    "mode": "remove",
                },
            },
        )
        p3 = json.loads(r3["content"][0]["text"])
        assert p3["updated_todos"][0]["linked_hunks"] == []
    finally:
        app.stop()
