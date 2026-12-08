"""Tests for flexible workspace scanning, MCP bilingual workflow, and Paper Visual Insights."""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

from config import AppConfig
from scanner import scan_workspace
from server import SidecarApp


def _http_json(url: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=5) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def _rpc(url: str, req_id: int, method: str, params: dict | None = None) -> dict:
    code, res = _http_json(url, method="POST", body={"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}})
    assert code == 200
    return res["result"]


def test_flexible_workspace_scanning_variants(tmp_path: Path) -> None:
    # 1) Singular docs/manuscript/<venue>/
    ws1 = tmp_path / "ws_singular"
    (ws1 / "docs" / "manuscript" / "IPM_r1").mkdir(parents=True)
    (ws1 / "docs" / "master_design.md").write_text("# Master\n", encoding="utf-8")
    (ws1 / "docs" / "manuscript" / "IPM_r1" / "main.tex").write_text("\\documentclass{article}\n", encoding="utf-8")
    res1 = scan_workspace(str(ws1))
    assert [m["name"] for m in res1["manuscripts"]] == ["IPM_r1"]
    assert res1["detected_container"] == "docs/manuscript"
    docs1 = {d["key"]: d["exists"] for d in res1["research_docs"]}
    assert docs1["master_design"] is True

    # 2) Direct open on docs/manuscripts/<venue>/ preserves parent project_root and docs/
    ws2 = tmp_path / "ws_direct_nested"
    ms2 = ws2 / "docs" / "manuscripts" / "ACL_2027"
    ms2.mkdir(parents=True)
    (ws2 / "docs" / "todo.md").write_text("# TODO\n", encoding="utf-8")
    (ms2 / "main.tex").write_text("\\documentclass{article}\n", encoding="utf-8")
    res2 = scan_workspace(str(ms2))
    assert res2["project_root"] == str(ws2.resolve())
    assert [m["name"] for m in res2["manuscripts"]] == ["ACL_2027"]
    assert {d["key"]: d["exists"] for d in res2["research_docs"]}["todo"] is True

    # 3) Root-level paper/ container
    ws3 = tmp_path / "ws_paper_root"
    (ws3 / "paper").mkdir(parents=True)
    (ws3 / "paper" / "paper.tex").write_text("\\documentclass{article}\n", encoding="utf-8")
    res3 = scan_workspace(str(ws3))
    assert [m["name"] for m in res3["manuscripts"]] == ["paper"]

    # 4) Bounded depth-2 fallback folder
    ws4 = tmp_path / "ws_depth2"
    (ws4 / "writing" / "draft_v1").mkdir(parents=True)
    (ws4 / "writing" / "draft_v1" / "main.tex").write_text("\\documentclass{article}\n", encoding="utf-8")
    res4 = scan_workspace(str(ws4))
    assert [m["name"] for m in res4["manuscripts"]] == ["draft_v1"]
    assert res4["layout_mode"] == "fallback"


def test_bilingual_mcp_delegation_stale_detection_and_insights(tmp_path: Path) -> None:
    repo = tmp_path / "paper_repo"
    ms_dir = repo / "docs" / "manuscripts" / "IPM_manuscript"
    (ms_dir / "datas").mkdir(parents=True)
    (ms_dir / "datas" / "README.md").write_text("Source: exp-01 accuracy run logs.\n", encoding="utf-8")
    (repo / "docs" / "claims_ledger.md").write_text(
        "| Claim ID | Core Claim | Supporting Experiment | Metric | Status | Target Section |\n"
        "| :--- | :--- | :--- | :--- | :---: | :--- |\n"
        "| C1 | Improve retrieval accuracy | `exp-01` | `94.2%` | Verified | Experiments |\n"
        "| C2 | Pending ablation | `exp-02` | `TBD` | Pending | Ablation |\n",
        encoding="utf-8",
    )
    (ms_dir / "refs.bib").write_text("@article{smith2025, title={Retrieval}}\n", encoding="utf-8")
    (ms_dir / "highlights.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\n\\begin{itemize}\n"
        "\\item Short highlight under 85 chars.\n"
        "\\item " + ("x" * 92) + "\n"
        "\\end{itemize}\n\\end{document}\n",
        encoding="utf-8",
    )
    tex_path = ms_dir / "main.tex"
    tex_path.write_text(
        "\\documentclass{article}\n"
        "\\title{Fast Adaptive Routing}\n"
        "\\author{Alice Zhang}\n"
        "\\begin{document}\n"
        "\\begin{abstract}\n"
        "This paper presents an innovative routing model.\n"
        "\\end{abstract}\n"
        "\\section{Introduction}\n"
        "We compare against \\cite{smith2025,missing2026} with T = 0.5.\n"
        "\\section{Experiments}\n"
        "Our method achieves 94.2\\% accuracy.\n"
        "\\appendix\n"
        "\\section{Implementation Details}\n"
        "We set T = 1.0 in supplementary training.\n"
        "\\end{document}\n",
        encoding="utf-8",
    )

    app = SidecarApp(config=AppConfig(path=tmp_path / "cfg.json"), initial_workspace=str(repo), enable_watchers=False)
    port = app.start(port=0)
    base = f"http://127.0.0.1:{port}"
    try:
        # 1. Extract EN segments via MCP
        seg_res = _rpc(base + "/mcp", 1, "tools/call", {"name": "get_bilingual_segments", "arguments": {"only_untranslated": True}})
        seg_payload = json.loads(seg_res["content"][0]["text"])
        segs = seg_payload["segments"]
        assert seg_payload["summary"]["untranslated"] == len(segs)
        title_seg = next(s for s in segs if s["kind"] == "title")
        intro_para = next(s for s in segs if s["section"] == "Introduction" and s["kind"] == "paragraph")
        app_para = next(s for s in segs if s["zone"] == "appendix" and s["kind"] == "paragraph")
        assert title_seg["en_text"] == "Fast Adaptive Routing"
        assert "Appendix" or "appendix" in app_para["zone"]

        # 2. Save Chinese translations via MCP -> writes <entry>_zh.md
        save_res = _rpc(
            base + "/mcp",
            2,
            "tools/call",
            {
                "name": "save_bilingual_translation",
                "arguments": {
                    "translations": [
                        {"id": title_seg["id"], "zh_text": "快速自适应路由方法"},
                        {"id": intro_para["id"], "zh_text": "我们将本文方法与现有基准进行了对比，设置 T = 0.5。"},
                    ],
                    "export_markdown": True,
                },
            },
        )
        save_payload = json.loads(save_res["content"][0]["text"])
        assert save_payload["summary"]["translated"] == 2
        zh_md = ms_dir / "main_zh.md"
        assert zh_md.is_file()
        zh_text = zh_md.read_text(encoding="utf-8")
        assert "# 快速自适应路由方法" in zh_text
        assert "我们将本文方法与现有基准进行了对比" in zh_text

        # 3. Edit English paragraph -> bilingual state automatically flags "stale"
        tex_path.write_text(
            tex_path.read_text(encoding="utf-8").replace("with T = 0.5.", "with T = 0.25 and extra baselines."),
            encoding="utf-8",
        )
        code, bi_state = _http_json(f"{base}/api/bilingual?manuscript=IPM_manuscript")
        assert code == 200
        assert bi_state["summary"]["stale"] == 1
        assert bi_state["summary"]["translated"] == 1

        # 4. Paper Visual Insights checks anonymity, highlights, citations, appendix radar, and claim matrix
        code, insights = _http_json(f"{base}/api/paper/insights?manuscript=IPM_manuscript")
        assert code == 200
        pf = {c["id"]: c for c in insights["preflight"]}
        assert pf["anonymity"]["status"] == "warn"
        assert pf["highlights"]["status"] == "fail"
        assert pf["citations"]["status"] == "fail"
        assert "missing2026" in pf["citations"]["details"][0]
        assert pf["datas_lineage"]["status"] == "pass"

        radar = insights["appendix_radar"]
        assert radar["has_appendix"] is True
        assert any(t["term"] == "innovative" for t in radar["ai_tells"])
        assert any("`t`" in w.lower() for w in radar["param_warnings"])

        claims = {c["id"]: c for c in insights["claim_matrix"]}
        assert claims["C1"]["health"] == "green"
        assert claims["C2"]["health"] == "red"

        # 5. Offline KaTeX font/CSS static serving with proper MIME types
        with urllib.request.urlopen(f"{base}/vendor/katex/katex.min.css", timeout=5) as css_resp:
            assert css_resp.status == 200
            assert "text/css" in (css_resp.headers.get("Content-Type") or "")
        with urllib.request.urlopen(f"{base}/vendor/katex/fonts/KaTeX_Main-Regular.woff2", timeout=5) as font_resp:
            assert font_resp.status == 200
            assert "font/woff2" in (font_resp.headers.get("Content-Type") or "")
            assert len(font_resp.read(16)) == 16
    finally:
        app.stop()


def test_offline_katex_and_academic_renderer_js() -> None:
    import shutil
    import subprocess

    repo_root = Path(__file__).resolve().parent.parent
    katex_dir = repo_root / "web" / "vendor" / "katex"
    assert (katex_dir / "katex.min.js").is_file()
    assert (katex_dir / "katex.min.css").is_file()
    assert (katex_dir / "fonts" / "KaTeX_Main-Regular.woff2").is_file()

    node_bin = shutil.which("node")
    assert node_bin, "Node.js is required to test web/academic_render.js"

    script = r"""
import { createRequire } from 'node:module';
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';

const require = createRequire(import.meta.url);
const katex = require('./web/vendor/katex/katex.min.js');
const { renderAcademicText } = await import(pathToFileURL('./web/academic_render.js').href);

const sample = [
  'The **adaptive** loss \\cite{smith2025} and Eq. \\eqref{eq:1} satisfy $L_i = \\alpha \\bm{x}_i^2$:',
  'Tasks ($\\ge$15\\,min), i.i.d.\\ rollouts, +3.0\\,pp vs.\\ 72.2%, using \\DiffSelect{}:',
  '\\begin{equation}',
  '\\mathcal{L} = \\sum_{i=1}^{N} \\frac{\\exp(s_i)}{Z} \\label{eq:1}',
  '\\end{equation}',
  '\\begin{align*}',
  'a &= b + c \\\\',
  'd &= e + f',
  '\\end{align*}',
  '- item one with <script>alert(1)</script> and $100 to $200 currency',
].join('\n');

const html = renderAcademicText(sample, { mode: 'en', kind: 'paragraph', katex });
assert.match(html, /class="katex"/);
assert.match(html, /class="acad-math-block"/);
assert.match(html, /class="acad-cite"/);
assert.match(html, /class="acad-ref"/);
assert.match(html, /<strong>adaptive<\/strong>/);
assert.match(html, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/);
assert.doesNotMatch(html, /<script>/);
assert.match(html, /\$100 to \$200/);
assert.doesNotMatch(html, /\\ge\$/);
assert.doesNotMatch(html, /\\DiffSelect\{\}/);
assert.match(html, /<span class="acad-macro">DiffSelect<\/span>/);
assert.doesNotMatch(html, /\\,|\\ /);
console.log('ACADEMIC_RENDER_OK');
"""
    proc = subprocess.run(
        [node_bin, "--input-type=module", "-e", script],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert proc.returncode == 0, f"Node test failed:\n{proc.stderr}\n{proc.stdout}"
    assert "ACADEMIC_RENDER_OK" in proc.stdout


def test_bilingual_filters_icml_frontmatter_and_expands_custom_macros(tmp_path: Path) -> None:
    from bilingual_manager import extract_bilingual_segments

    ms = tmp_path / "docs" / "manuscripts" / "ICML_2027"
    ms.mkdir(parents=True)
    (ms / "main.tex").write_text(
        "\\documentclass{article}\n"
        "\\newcommand{\\DiffSelect}{\\textsc{DiffSelect}}\n"
        "\\externaldocument{appendix_supp}\n"
        "\\begin{document}\n"
        "\\twocolumn[\n"
        "\\icmltitle{When Not to Trust a Coding Agent's Patch:\\texorpdfstring{\\\\}{ } Execution-Grounded Falsification}\n"
        "\\icmlsetsymbol{equal}{*}\n"
        "\\begin{icmlauthorlist}\n"
        "\\icmlauthor{Anonymous Authors}{anon}\n"
        "\\end{icmlauthorlist}\n"
        "\\icmlaffiliation{anon}{Anonymous Institution}\n"
        "\\icmlcorrespondingauthor{Anonymous Authors}{anonymous@example.com}\n"
        "\\icmlkeywords{Agents, Verification}\n"
        "\\vskip 0.3in\n"
        "]\n"
        "\\printAffiliationsAndNotice{}\n"
        "\\begin{abstract}\n"
        "We audit 267 tasks ($\\ge$15\\,min) and introduce \\DiffSelect{} for verification.\n"
        "\\end{abstract}\n"
        "\\section{Introduction}\n"
        "Because i.i.d.\\ rollouts share blind spots, \\DiffSelect{} improves accuracy.\n"
        "\\bibliographystyle{icml2027}\n"
        "\\bibliography{refs}\n"
        "\\end{document}\n",
        encoding="utf-8",
    )

    entry, segs = extract_bilingual_segments(ms)
    assert entry == "main.tex"
    kinds = [s["kind"] for s in segs]
    assert kinds == ["title", "abstract", "heading", "paragraph"]
    assert "When Not to Trust a Coding Agent's Patch: Execution-Grounded Falsification" == segs[0]["en_text"]
    assert "DiffSelect" in segs[1]["en_text"]
    assert "\\DiffSelect" not in segs[1]["en_text"]
    assert "$\\ge$15\\,min" in segs[1]["en_text"]
    joined = "\n".join(s["en_text"] for s in segs)
    for noise in ("icmlsetsymbol", "icmlauthorlist", "icmlaffiliation", "icmlcorrespondingauthor", "twocolumn", "externaldocument", "printAffiliationsAndNotice", "vskip"):
        assert noise not in joined


def test_claim_matrix_parses_chinese_five_column_ledger(tmp_path: Path) -> None:
    repo = tmp_path / "cn_ledger_repo"
    ms_dir = repo / "docs" / "manuscripts" / "ICML_2027"
    (ms_dir / "datas").mkdir(parents=True)
    (repo / "docs" / "figures").mkdir(parents=True)
    (repo / "docs" / "figures" / "summary.csv").write_text("k,v\n1,77.2\n", encoding="utf-8")
    (ms_dir / "datas" / "README.md").write_text("包含 pure-iid-20261130-N2-runs.csv 来源说明。\n", encoding="utf-8")
    (repo / "docs" / "claims_ledger.md").write_text(
        "# 证据台账（v6 主线版）\n\n"
        "## 第一段故事：动机诊断（C1）\n\n"
        "| ID | 结论 | 精确数字 | 数据与记录出处 | 强度 |\n"
        "|---|---|---|---|---|\n"
        "| E14 | 失败轨迹主动交付非空补丁 | 99.6%（247/248） | [N2 日志](figures/summary.csv) | **A** |\n"
        "| E21 | 在线评审额外开销 | +266.6% | 未记录外部脚本 | B |\n"
        "| T1 | 观测可区分度上界 | Theorem 2.1 | [证明文档](证明.md) | 已证 |\n",
        encoding="utf-8",
    )
    (repo / "docs" / "证明.md").write_text("# 证明\n", encoding="utf-8")
    (ms_dir / "main.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\n"
        "Our method observes 99.6\\% delivery rate in Theorem 2.1.\n"
        "\\end{document}\n",
        encoding="utf-8",
    )

    app = SidecarApp(config=AppConfig(path=tmp_path / "cfg_cn.json"), initial_workspace=str(repo), enable_watchers=False)
    port = app.start(port=0)
    try:
        code, insights = _http_json(f"http://127.0.0.1:{port}/api/paper/insights?manuscript=ICML_2027")
        assert code == 200
        rows = {r["id"]: r for r in insights["claim_matrix"]}
        assert rows["E14"]["health"] == "green"
        assert rows["E14"]["ledger_status"] == "A"
        assert rows["E14"]["has_data_trace"] is True
        assert rows["E14"]["in_manuscript"] is True
        assert "第一段故事" in rows["E14"]["target_section"]
        assert rows["E21"]["health"] == "amber"
        assert rows["T1"]["ledger_status"] == "已证"
        assert rows["T1"]["has_data_trace"] is True

        board = insights["docs_board"]
        assert board["ledger"]["exists"] is True
        assert board["ledger"]["counts"]["total"] == 3
        assert board["ledger"]["counts"]["A"] == 1
        assert board["ledger"]["counts"]["已证"] == 1
    finally:
        app.stop()


def test_insights_false_positive_fixes_and_mcp_resolution(tmp_path: Path) -> None:
    repo = tmp_path / "adv_repo"
    ms_dir = repo / "docs" / "manuscripts" / "ICML_2027"
    ms_dir.mkdir(parents=True)
    (repo / "docs" / "claims_ledger.md").write_text(
        "# 证据台账\n\n2026-12-08 更新\n\n"
        "## 核心结果\n\n"
        "| ID | 结论 | 精确数字 | 数据与记录出处 | 强度 |\n"
        "|---|---|---|---|---|\n"
        "| E1 | 主增益显著 | **77.2%** | exp-01 | A |\n",
        encoding="utf-8",
    )
    (repo / "docs" / "todo.md").write_text(
        "# 待办事项与预算排期\n\n2026-12-08 更新\n\n"
        "## 1. 已完成实验封板总表\n"
        "- [x] **P0｜基线封板** — 已完成\n"
        "  - 结论：E1 达标\n\n"
        "## 2. 当前推进中与待办事项\n"
        "### P2｜补充验证\n"
        "- [ ] **P2.1 补充 Table 7 标准差**\n",
        encoding="utf-8",
    )
    (ms_dir / "main.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\n"
        "\\section{Introduction}\n"
        "Threshold $\\hat\\tau_{0.10}=0.45$ and fallback $\\hat\\tau=0$, consistency $\\alpha=0.260$.\n"
        "\\begin{table}\\begin{tabular}{lc} M & --- \\\\ A & --- \\\\ B & --- \\\\ \\end{tabular}\\end{table}\n"
        "\\section{Experiments}\nMain result 77.2\\%.\n"
        "\\appendix\n"
        "\\section{Additional Tables}\n"
        "Grid scan stops at $\\tau=0.50$; error level $\\alpha_{\\mathrm{e}}=0.05$; fallback $\\hat\\tau=0$, consistency $\\alpha=0.260$.\n"
        "\\begin{table}\\caption{Exact binomial p-values}\\label{tab:binom}\\begin{tabular}{lc} X & $p=0.001$ \\\\ Y & --- \\\\ Z & --- \\\\ \\end{tabular}\\end{table}\n"
        "\\begin{table}\\caption{Split summary}\\label{tab:split_ltt}\\begin{tabular}{lc} Mean & 60.8\\% \\\\ \\end{tabular}\\end{table}\n"
        "\\end{document}\n",
        encoding="utf-8",
    )

    app = SidecarApp(config=AppConfig(path=tmp_path / "cfg_adv.json"), initial_workspace=str(repo), enable_watchers=False)
    port = app.start(port=0)
    base = f"http://127.0.0.1:{port}"
    try:
        code, insights = _http_json(f"{base}/api/paper/insights?manuscript=ICML_2027")
        assert code == 200
        radar = insights["appendix_radar"]
        # Tabular `& --- &` must NOT trigger prose em-dash warnings
        assert not any("em-dash" in t["term"] for t in radar["ai_tells"])
        # Subscripted `\hat\tau_{0.10}`, `\alpha_e`, and `\tau=0.50` must not produce spurious bare `tau`/`alpha` collisions
        assert not any("`alpha`" in w or "`tau`" in w for w in radar["param_warnings"])
        # Only tab:split_ltt lacks stats; tab:binom has $p=0.001$ so must NOT be flagged
        assert any("tab:split_ltt" in w for w in radar["param_warnings"])
        assert not any("tab:binom" in w for w in radar["param_warnings"])

        # Todo board parsing works cleanly
        board = insights["docs_board"]
        assert board["todo"]["counts"]["completed"] == 1
        assert board["todo"]["counts"]["active"] == 1

        # MCP audit_paper_insights & resolve_insight_finding roundtrip
        rpc_req = urllib.request.Request(
            f"{base}/mcp",
            data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "audit_paper_insights", "arguments": {}}}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(rpc_req, timeout=5) as resp:
            audit_res = json.loads(json.loads(resp.read().decode("utf-8"))["result"]["content"][0]["text"])
        active_ids = [f["id"] for f in audit_res["ai_audit"]["active_findings"]]
        assert "table:tab:split_ltt" in active_ids

        dismiss_req = urllib.request.Request(
            f"{base}/mcp",
            data=json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "resolve_insight_finding",
                        "arguments": {
                            "finding_id": "table:tab:split_ltt",
                            "action": "dismiss",
                            "reason": "Verified split quantiles reported cleanly",
                        },
                    },
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(dismiss_req, timeout=5) as resp:
            dismiss_res = json.loads(json.loads(resp.read().decode("utf-8"))["result"]["content"][0]["text"])
        assert dismiss_res["counts"]["dismissed"] >= 1
        assert (ms_dir / ".rebuttal_insights_override.json").is_file()

        with urllib.request.urlopen(
            urllib.request.Request(
                f"{base}/mcp",
                data=json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "audit_paper_insights", "arguments": {}}}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            ),
            timeout=5,
        ) as resp:
            audit_after = json.loads(json.loads(resp.read().decode("utf-8"))["result"]["content"][0]["text"])
        assert "table:tab:split_ltt" not in [f["id"] for f in audit_after["ai_audit"]["active_findings"]]
    finally:
        app.stop()
