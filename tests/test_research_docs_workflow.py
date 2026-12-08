"""Regression tests for research-docs-workflow skill packaging and app alignment."""

from __future__ import annotations

import json
import re
import urllib.request
from pathlib import Path

from config import AppConfig
from diff_engine import _backfill_missing_assets, _sync_manuscript_to_build
from scanner import scan_workspace
from server import SidecarApp
from skills_manager import install_skills_to_target
from watcher import _fast_should_drop_manuscript

REPO_ROOT = Path(__file__).resolve().parent.parent

EXPECTED_SKILLS = (
    "research-docs-workflow",
    "research-idea-and-intuition",
    "literature-and-evidence",
    "experiment-and-ledger",
    "academic-paper-writing",
    "paper-review-and-integrity",
    "paper-rebuttal-workflow",
)


def test_skill_package_follows_agent_skills_standard() -> None:
    skills_root = REPO_ROOT / "skills"
    found_dirs = sorted(p.name for p in skills_root.iterdir() if p.is_dir())
    assert set(found_dirs) == set(EXPECTED_SKILLS)

    for skill_name in EXPECTED_SKILLS:
        skill_dir = skills_root / skill_name
        skill_md = skill_dir / "SKILL.md"
        assert skill_md.is_file(), f"SKILL.md must exist at skills/{skill_name}/SKILL.md"

        text = skill_md.read_text(encoding="utf-8")
        m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n(.*)$", text, flags=re.DOTALL)
        assert m, f"{skill_name}/SKILL.md must start with YAML frontmatter delimited by ---"
        frontmatter, body = m.group(1), m.group(2)

        name_match = re.search(r"^name:\s*(.+)$", frontmatter, flags=re.MULTILINE)
        desc_match = re.search(r"^description:\s*(.+)$", frontmatter, flags=re.MULTILINE)
        assert name_match and name_match.group(1).strip() == skill_name
        assert desc_match and 20 < len(desc_match.group(1).strip()) <= 1024
        assert "## Optional Rebuttal-Sidecar MCP Acceleration" in body
        assert "简体中文" in body, f"{skill_name}/SKILL.md must enforce Simplified Chinese user-facing docs"

    docs_skill_dir = skills_root / "research-docs-workflow"
    for rel in (
        "assets/master_design.md",
        "assets/claims_ledger.md",
        "assets/todo.md",
        "assets/datas_README.md",
        "assets/gitignore.snippet",
    ):
        assert (docs_skill_dir / rel).is_file(), f"Missing skill asset: {rel}"

    ledger_tpl = (docs_skill_dir / "assets" / "claims_ledger.md").read_text(encoding="utf-8")
    assert "# 证据台账" in ledger_tpl
    assert "## 台账规则" in ledger_tpl
    assert "| ID | 结论 | 精确数字 | 数据与记录出处 | 强度 |" in ledger_tpl

    todo_tpl = (docs_skill_dir / "assets" / "todo.md").read_text(encoding="utf-8")
    assert "# 待办事项与预算排期" in todo_tpl
    assert "已完成实验封板总表" in todo_tpl
    assert "P0" in todo_tpl and "P3" in todo_tpl

    master_tpl = (docs_skill_dir / "assets" / "master_design.md").read_text(encoding="utf-8")
    assert "# 课题主文档" in master_tpl
    datas_tpl = (docs_skill_dir / "assets" / "datas_README.md").read_text(encoding="utf-8")
    assert "# 论文数据溯源说明" in datas_tpl

    assert "Appendix Hygiene & Main-Appendix Alignment" in (
        skills_root / "academic-paper-writing" / "SKILL.md"
    ).read_text(encoding="utf-8")
    assert "Dual-Track Pre-Submission AI Review" in (
        skills_root / "paper-review-and-integrity" / "SKILL.md"
    ).read_text(encoding="utf-8")
    assert "Handling Appendix-Heavy / AI-Assisted Review Criticisms" in (
        skills_root / "paper-rebuttal-workflow" / "SKILL.md"
    ).read_text(encoding="utf-8")


def test_scan_workspace_ignores_latex_templates_and_detects_research_docs(tmp_path: Path) -> None:
    docs_dir = tmp_path / "docs"
    manuscripts_dir = docs_dir / "manuscripts"
    manuscripts_dir.mkdir(parents=True)

    # Create 2 of the 3 core docs (leave todo.md absent to verify both states)
    (docs_dir / "master_design.md").write_text("# Master Design\n", encoding="utf-8")
    (docs_dir / "claims_ledger.md").write_text("# Claims Ledger\n", encoding="utf-8")

    # Journal raw template folder WITHOUT .gitignore (must still be skipped!)
    tpl_dir = manuscripts_dir / "latex_templates" / "elsevier_cas"
    tpl_dir.mkdir(parents=True)
    (manuscripts_dir / "latex_templates" / "sample.tex").write_text(
        "\\documentclass{article}\n\\begin{document}Template\\end{document}\n",
        encoding="utf-8",
    )

    # Real submission folder
    ipm_dir = manuscripts_dir / "IPM_manuscript"
    (ipm_dir / "figures").mkdir(parents=True)
    (ipm_dir / "figure_edit").mkdir()
    (ipm_dir / "datas").mkdir()
    (ipm_dir / "datas" / "README.md").write_text("# Data Lineage\n", encoding="utf-8")
    (ipm_dir / "main.tex").write_text(
        "\\documentclass{article}\n\\begin{document}Real paper\\end{document}\n",
        encoding="utf-8",
    )

    result = scan_workspace(str(tmp_path))
    assert [m["name"] for m in result["manuscripts"]] == ["IPM_manuscript"]

    ms = result["manuscripts"][0]
    assert ms["has_figure_edit"] is True
    assert ms["has_datas_dir"] is True
    assert ms["has_datas_readme"] is True

    docs_map = {d["key"]: d for d in result["research_docs"]}
    assert docs_map["master_design"]["exists"] is True
    assert docs_map["claims_ledger"]["exists"] is True
    assert docs_map["todo"]["exists"] is False


def test_sync_and_backfill_skip_figure_edit_datas_and_pptx(tmp_path: Path) -> None:
    src_dir = tmp_path / "IPM_manuscript"
    (src_dir / "figures").mkdir(parents=True)
    (src_dir / "figure_edit").mkdir()
    (src_dir / "datas").mkdir()
    (src_dir / "main.tex").write_text("\\documentclass{article}\n", encoding="utf-8")
    (src_dir / "refs.bib").write_text("@article{k, title={T}}\n", encoding="utf-8")
    (src_dir / "figures" / "arch.pdf").write_bytes(b"%PDF-1.4")
    (src_dir / "figure_edit" / "arch.pptx").write_bytes(b"PK-fake-pptx")
    (src_dir / "figure_edit" / "arch.svg").write_text("<svg/>", encoding="utf-8")
    (src_dir / "datas" / "raw.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    (src_dir / "datas" / "README.md").write_text("# Lineage\n", encoding="utf-8")

    build_dir = tmp_path / "build"
    _sync_manuscript_to_build(src_dir, build_dir, entry_stem="main")

    assert (build_dir / "main.tex").is_file()
    assert (build_dir / "refs.bib").is_file()
    assert (build_dir / "figures" / "arch.pdf").is_file()
    assert not (build_dir / "figure_edit").exists()
    assert not (build_dir / "datas").exists()

    old_dir = tmp_path / "old"
    (old_dir / "figures").mkdir(parents=True)
    (old_dir / "figure_edit").mkdir()
    (old_dir / "datas").mkdir()
    (old_dir / "figures" / "legacy.pdf").write_bytes(b"%PDF-legacy")
    (old_dir / "figure_edit" / "old.pptx").write_bytes(b"PK-old-pptx")
    (old_dir / "datas" / "old.csv").write_text("x\n1\n", encoding="utf-8")

    _backfill_missing_assets(old_dir, build_dir)
    assert (build_dir / "figures" / "legacy.pdf").is_file()
    assert not (build_dir / "figure_edit").exists()
    assert not (build_dir / "datas").exists()


def test_watcher_drops_latex_templates_figure_edit_and_datas(tmp_path: Path) -> None:
    ms_root = tmp_path / "docs" / "manuscripts"
    assert _fast_should_drop_manuscript(str(ms_root / "latex_templates" / "main.tex")) is True
    assert _fast_should_drop_manuscript(str(ms_root / "IPM_manuscript" / "figure_edit" / "fig1.pptx")) is True
    assert _fast_should_drop_manuscript(str(ms_root / "IPM_manuscript" / "datas" / "README.md")) is True
    assert _fast_should_drop_manuscript(str(ms_root / "IPM_manuscript" / "main.tex")) is False
    assert _fast_should_drop_manuscript(str(ms_root / "IPM_manuscript" / ".rebuttal_todo.json")) is False


def test_http_research_docs_crud_and_template_init(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "docs" / "manuscripts").mkdir(parents=True)
    app = SidecarApp(config=AppConfig(path=tmp_path / "cfg.json"), initial_workspace=str(repo), enable_watchers=False)
    port = app.start(port=0)
    base = f"http://127.0.0.1:{port}"
    try:
        with urllib.request.urlopen(f"{base}/api/research-docs", timeout=5) as resp:
            listing = json.loads(resp.read().decode("utf-8"))
        assert len(listing["docs"]) == 3
        assert all(not d["exists"] for d in listing["docs"])

        init_req = urllib.request.Request(
            f"{base}/api/research-docs",
            data=json.dumps({"key": "master_design", "init_template": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="PUT",
        )
        with urllib.request.urlopen(init_req, timeout=5) as resp:
            created = json.loads(resp.read().decode("utf-8"))
        assert created["doc"]["exists"] is True
        assert "课题主文档" in created["doc"]["content"]
        assert (repo / "docs" / "master_design.md").is_file()

        for extra_key, expected_hdr in (("claims_ledger", "# 证据台账"), ("todo", "# 待办事项与预算排期")):
            extra_req = urllib.request.Request(
                f"{base}/api/research-docs",
                data=json.dumps({"key": extra_key, "init_template": True}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="PUT",
            )
            with urllib.request.urlopen(extra_req, timeout=5) as resp:
                extra_doc = json.loads(resp.read().decode("utf-8"))
            assert expected_hdr in extra_doc["doc"]["content"]

        edit_req = urllib.request.Request(
            f"{base}/api/research-docs",
            data=json.dumps({"key": "todo", "content": "# TODO\n- [x] Done\n"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="PUT",
        )
        with urllib.request.urlopen(edit_req, timeout=5) as resp:
            saved = json.loads(resp.read().decode("utf-8"))
        assert saved["doc"]["exists"] is True
        assert "- [x] Done" in saved["doc"]["content"]

        with urllib.request.urlopen(f"{base}/api/research-docs?key=todo", timeout=5) as resp:
            fetched = json.loads(resp.read().decode("utf-8"))
        assert fetched["content"] == "# TODO\n- [x] Done\n"

        # Desktop Skills status & custom install target test
        with urllib.request.urlopen(f"{base}/api/skills", timeout=5) as resp:
            skills_status = json.loads(resp.read().decode("utf-8"))
        assert len(skills_status["skills"]) == 7
        assert len(skills_status["targets"]) >= 5

        dest = tmp_path / "client_skills"
        synced = install_skills_to_target("custom", custom_dir=dest)
        assert synced["count"] == 7
        for s in EXPECTED_SKILLS:
            assert (dest / s / "SKILL.md").is_file()
        assert (dest / "research-docs-workflow" / "assets" / "master_design.md").is_file()
    finally:
        app.stop()


def test_watcher_monitors_docs_dir_and_emits_research_doc_updates(tmp_path: Path) -> None:
    import time
    from watcher import ManuscriptWatcher

    docs_dir = tmp_path / "docs"
    ms_dir = docs_dir / "manuscripts" / "M1"
    ms_dir.mkdir(parents=True)
    (ms_dir / "main.tex").write_text("\\documentclass{article}\n", encoding="utf-8")
    ledger = docs_dir / "claims_ledger.md"
    ledger.write_text("# 证据台账\n", encoding="utf-8")

    changed: list[str] = []
    w = ManuscriptWatcher(
        on_auto_compile=lambda _m: None,
        on_source_dirty=lambda _m, _f: None,
        on_todo_changed=lambda _m: None,
        was_self_todo_write=lambda _p: False,
        on_research_docs_changed=lambda fname: changed.append(fname),
    )
    w.configure(ms_dir.parent, "M1", False, 500, docs_dir=docs_dir)
    try:
        time.sleep(0.25)
        ledger.write_text("# 证据台账\nUpdated line\n", encoding="utf-8")
        deadline = time.time() + 4.0
        while time.time() < deadline and "claims_ledger.md" not in changed:
            time.sleep(0.05)
        assert "claims_ledger.md" in changed
    finally:
        w.stop()

