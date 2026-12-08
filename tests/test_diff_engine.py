"""Tests for TeX flattener, compiler config resolution, and sandboxed Clean+Diff build."""

from pathlib import Path

from diff_engine import (
    _parse_extra_args,
    builtin_tex_diff,
    detect_tex_engine,
    flatten_tex,
    parse_latex_errors,
    run_compile_job,
)
from proc_utils import check_toolchain, run_cmd
from scanner import resolve_workspace


def test_flatten_tex_handles_nested_input_comments_and_cycles(tmp_path: Path) -> None:
    sections = tmp_path / "sections"
    sections.mkdir()
    (sections / "intro.tex").write_text("Hello from intro.\n\\input{sections/nested}\n", encoding="utf-8")
    (sections / "nested.tex").write_text("Nested text.\n\\input{main}\n", encoding="utf-8")
    main = tmp_path / "main.tex"
    main.write_text(
        "\\documentclass{article}\n"
        "% \\input{sections/does_not_exist}\n"
        "\\begin{document}\n"
        "\\input{sections/intro}\n"
        "\\end{document}\n",
        encoding="utf-8",
    )

    flat = flatten_tex(main, tmp_path)
    assert "Hello from intro." in flat
    assert "Nested text." in flat
    assert "Skipped circular include: main.tex" in flat
    assert "% \\input{sections/does_not_exist}" in flat


def test_detect_tex_engine_and_error_parser() -> None:
    assert detect_tex_engine("\\usepackage{ctex}", preferred="auto", default_engine="auto") == "xelatex"
    assert detect_tex_engine("% !TEX program = lualatex\n\\documentclass{article}") == "lualatex"
    assert detect_tex_engine("\\usepackage{ctex}", preferred="pdflatex", default_engine="xelatex") == "pdflatex"
    assert detect_tex_engine("\\documentclass{article}", preferred="auto", default_engine="lualatex") == "lualatex"
    assert _parse_extra_args('-shell-escape "--synctex=1"') == ["-shell-escape", "--synctex=1"]

    errs = parse_latex_errors("./main.tex:42: Undefined control sequence.\n! LaTeX Error: Missing \\begin{document}.")
    assert errs[0] == {"file": "./main.tex", "line": 42, "message": "Undefined control sequence."}


def test_builtin_tex_diff_highlights_prose_and_preserves_commands() -> None:
    old_tex = (
        "\\documentclass{article}\n"
        "\\begin{document}\n"
        "\\author{Alice\\\\Bob}\n"
        "Rank \\& Sort improves 50\\% at \\$10 \\cite{a,b}.\n"
        "\\caption{Score $p$ ($q_i$ in text).}\n"
        "\\begin{tabular}{ll}A & B\\\\\\end{tabular}\n"
        "Initial baseline text.\n"
        "\\end{document}\n"
    )
    new_tex = (
        "\\documentclass{article}\n"
        "\\begin{document}\n"
        "\\author{Alice\\\\Bob}\n"
        "Rank \\& Sort improves 50\\% at \\$10 \\cite{a,b}.\n"
        "\\caption{Updated score $p$ ($q_i$ in text).}\n"
        "\\begin{tabular}{ll}A & B\\\\\\end{tabular}\n"
        "Updated rebuttal text.\n"
        "\\end{document}\n"
    )
    diff = builtin_tex_diff(old_tex, new_tex)
    assert "\\DIFdel{" in diff
    assert "\\DIFadd{" in diff
    assert "\\cite{a,b}" in diff
    assert "Rank \\& Sort" in diff
    assert "Rank & Sort" not in diff
    assert "Alice\\\\Bob" in diff
    assert "50\\% at \\$10" in diff
    assert "\\begin{tabular}{ll}A & B\\\\\\end{tabular}" in diff
    assert diff.count("{") == diff.count("}")
    assert "\\IfFileExists{ulem.sty}{\\usepackage{ulem}\\normalem}" in diff
    assert "\\usepackage[normalem]{ulem}" not in diff


def test_end_to_end_sandboxed_clean_and_diff_compilation(tmp_path: Path) -> None:
    tools = check_toolchain()["tools"]
    if not tools["pdflatex"]["available"]:
        return

    run_cmd(["git", "init"], cwd=tmp_path)
    run_cmd(["git", "config", "user.name", "Test User"], cwd=tmp_path)
    run_cmd(["git", "config", "user.email", "test@example.com"], cwd=tmp_path)

    manuscripts = tmp_path / "docs" / "manuscripts"
    paper = manuscripts / "demo_paper"
    sections = paper / "sections"
    sections.mkdir(parents=True)

    (manuscripts / "references.bib").write_text(
        "@article{smith2024, title={Demo}, author={Smith}, journal={Test}, year={2024}}\n",
        encoding="utf-8",
    )
    diagrams = paper / "diagrams"
    diagrams.mkdir()
    (diagrams / "custom_fig.pdf").write_bytes(b"%PDF-1.4\n")
    (paper / "metrics.csv").write_text("x,y\n1,2\n", encoding="utf-8")
    (sections / "intro.tex").write_text(
        "Rank \\& Sort initial baseline text \\cite{smith2024}.\n",
        encoding="utf-8",
    )
    (paper / "main.tex").write_text(
        "\\documentclass{article}\n"
        "\\author{Author One\\\\Line Two}\n"
        "\\begin{document}\n"
        "\\input{sections/intro}\n"
        "\\bibliographystyle{plain}\n"
        "\\bibliography{../references}\n"
        "\\end{document}\n",
        encoding="utf-8",
    )

    run_cmd(["git", "add", "."], cwd=tmp_path)
    run_cmd(["git", "commit", "-m", "v1 submitted"], cwd=tmp_path)
    run_cmd(["git", "tag", "v1"], cwd=tmp_path)

    # Modify section in working tree without polluting paper/ with diff.tex or .aux
    (sections / "intro.tex").write_text(
        "Rank \\& Sort updated rebuttal text with new evidence \\cite{smith2024}.\n",
        encoding="utf-8",
    )

    ws = resolve_workspace(str(tmp_path))
    result = run_compile_job(
        ws=ws,
        manuscript_name="demo_paper",
        baseline={"type": "git", "ref": "v1"},
        preferred_engine="pdflatex",
        compiler_settings={"recipe": "auto", "compile_timeout": 120},
    )

    assert Path(result["clean_pdf"]).is_file()
    assert Path(result["diff_pdf"]).is_file()
    clean_dir = Path(result["clean_pdf"]).parent
    diff_dir = Path(result["diff_pdf"]).parent
    assert (clean_dir / "diagrams" / "custom_fig.pdf").is_file()
    assert (diff_dir / "metrics.csv").is_file()
    # Ensure host manuscript directory remains completely clean (no .aux/.log/diff.tex)
    assert not (paper / "main.aux").exists()
    assert not (paper / "diff.tex").exists()


def test_compile_coordinator_non_deadlocking_enqueue_and_error(tmp_path: Path) -> None:
    import time
    from diff_engine import CompileCoordinator

    events: list[str] = []
    coord = CompileCoordinator(on_event=lambda ev, _: events.append(ev))
    try:
        coord.mark_dirty("missing_paper", "main.tex")
        assert coord.get_status("missing_paper")["dirty"] is True

        ws = resolve_workspace(str(tmp_path))
        coord.enqueue(ws, "missing_paper", None, "pdflatex", {})
        for _ in range(20):
            st = coord.get_status("missing_paper")
            if st["state"] == "error":
                break
            time.sleep(0.05)
        assert coord.get_status("missing_paper")["state"] == "error"
        assert "COMPILE_START" in events and "COMPILE_ERROR" in events
    finally:
        coord.stop()


def test_persistent_cache_hydrates_clean_and_companion_pdfs(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    paper = tmp_path / "repo" / "docs" / "manuscripts" / "demo_paper"
    paper.mkdir(parents=True)
    (paper / "main.tex").write_text("\\documentclass{article}\n\\begin{document}Main\\end{document}\n", encoding="utf-8")
    (paper / "highlights.tex").write_text("\\documentclass{article}\n\\begin{document}\\begin{itemize}\\item Key result.\\end{itemize}\\end{document}\n", encoding="utf-8")

    tools = check_toolchain()["tools"]
    if not tools["pdflatex"]["available"]:
        return

    ws = resolve_workspace(str(tmp_path / "repo"))
    res_main = run_compile_job(ws, "demo_paper", None, "pdflatex", {"recipe": "engine_only"})
    res_hl = run_compile_job(ws, "demo_paper", None, "pdflatex", {"recipe": "engine_only"}, target_tex="highlights.tex")
    assert Path(res_main["clean_pdf"]).is_file()
    assert Path(res_hl["companion_pdfs"]["highlights.tex"]).is_file()

    # Brand-new coordinator must hydrate cached PDFs immediately without recompiling
    from diff_engine import CompileCoordinator

    coord2 = CompileCoordinator()
    try:
        st = coord2.get_status("demo_paper", ws=ws)
        assert st["state"] == "success"
        assert st["has_clean"] is True
        assert "highlights.tex" in st["companion_pdfs"]
    finally:
        coord2.stop()


def test_diff_compilation_across_relocated_and_split_git_baseline(tmp_path: Path, monkeypatch) -> None:
    tools = check_toolchain()["tools"]
    if not tools["pdflatex"]["available"]:
        return
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))

    run_cmd(["git", "init"], cwd=tmp_path)
    run_cmd(["git", "config", "user.name", "Test User"], cwd=tmp_path)
    run_cmd(["git", "config", "user.email", "test@example.com"], cwd=tmp_path)

    # Commit 1: manuscript lived at repo root under old filename paper.tex
    (tmp_path / "paper.tex").write_text(
        "\\documentclass{article}\n"
        "\\begin{document}\n"
        "Original root-level draft paragraph for IPM review.\n"
        "\\end{document}\n",
        encoding="utf-8",
    )
    run_cmd(["git", "add", "."], cwd=tmp_path)
    run_cmd(["git", "commit", "-m", "v1 at root"], cwd=tmp_path)
    c1_hash = run_cmd(["git", "rev-parse", "--short", "HEAD"], cwd=tmp_path).stdout.strip()

    # Commit 2: relocate into docs/manuscripts/ipm_manuscript and split into sections/
    ms_dir = tmp_path / "docs" / "manuscripts" / "ipm_manuscript"
    (ms_dir / "sections").mkdir(parents=True)
    (ms_dir / "sections" / "intro.tex").write_text(
        "Revised paragraph after relocating under docs manuscripts.\n",
        encoding="utf-8",
    )
    (ms_dir / "main.tex").write_text(
        "\\documentclass{article}\n"
        "\\begin{document}\n"
        "\\input{sections/intro}\n"
        "\\end{document}\n",
        encoding="utf-8",
    )
    run_cmd(["git", "rm", "paper.tex"], cwd=tmp_path)
    run_cmd(["git", "add", "."], cwd=tmp_path)
    run_cmd(["git", "commit", "-m", "relocate and split"], cwd=tmp_path)

    ws = resolve_workspace(str(tmp_path))
    result = run_compile_job(
        ws=ws,
        manuscript_name="ipm_manuscript",
        baseline={"type": "git", "ref": c1_hash},
        preferred_engine="pdflatex",
        compiler_settings={"recipe": "engine_only", "compile_timeout": 120},
    )
    assert Path(result["clean_pdf"]).is_file()
    assert Path(result["diff_pdf"]).is_file()


def test_missing_package_error_attribution_and_merging(tmp_path: Path) -> None:
    log_sample = (
        "(./main.tex\n"
        "! LaTeX Error: File `subcaption.sty' not found.\n\n"
        "Type X to quit or <RETURN> to proceed,\n"
        "or enter new name. (Default extension: sty)\n\n"
        "Enter file name:\n"
        "./main.tex:8: Emergency stop.\n"
        "<read *>\n\n"
        "l.8 \\usepackage\n"
        "               {booktabs}\n"
    )

    # Case A: with source .tex present -> resolves exact line 7 of \usepackage{subcaption}
    tex_file = tmp_path / "main.tex"
    tex_file.write_text(
        "\\documentclass{article}\n"
        "\\usepackage{amsmath}\n"
        "\\usepackage{graphicx}\n"
        "\\usepackage{hyperref}\n"
        "\\usepackage{geometry}\n"
        "\\usepackage{cite}\n"
        "\\usepackage{subcaption}\n"
        "\\usepackage{booktabs}\n",
        encoding="utf-8",
    )
    errs_with_src = parse_latex_errors(log_sample, tex_path=tex_file)
    assert len(errs_with_src) == 1
    assert errs_with_src[0]["file"] == "./main.tex"
    assert errs_with_src[0]["line"] == 7
    assert "subcaption.sty" in errs_with_src[0]["message"]

    # Case B: log-only without source .tex -> backs off 1 line from Emergency stop l.8 to line 7
    errs_log_only = parse_latex_errors(log_sample)
    assert len(errs_log_only) == 1
    assert errs_log_only[0]["file"] == "./main.tex"
    assert errs_log_only[0]["line"] == 7


def test_compile_clears_stale_log_tail_and_persists_engine(tmp_path: Path, monkeypatch) -> None:
    import time
    from config import AppConfig
    from diff_engine import CompileError
    from server import SidecarApp

    ws_root = tmp_path / "ws"
    ms_dir = ws_root / "docs" / "manuscripts" / "m1"
    ms_dir.mkdir(parents=True)
    (ms_dir / "main.tex").write_text("\\documentclass{article}\n\\begin{document}Hi\\end{document}\n", encoding="utf-8")

    cfg = AppConfig(tmp_path / "cfg_compile.json")
    app = SidecarApp(config=cfg, initial_workspace=str(ws_root), enable_watchers=False)

    call_count = 0

    def fake_run_compile_job(**kwargs):
        nonlocal call_count
        call_count += 1
        time.sleep(0.12)
        eng = kwargs.get("preferred_engine") or "pdflatex"
        raise CompileError(
            f"Simulated compile failure #{call_count}",
            errors=[{"file": "./main.tex", "line": 3, "message": "Missing pkg"}],
            log_tail=f"STALE_LOG_MARKER_{call_count}",
            engine=eng,
        )

    monkeypatch.setattr("diff_engine.run_compile_job", fake_run_compile_job)

    try:
        # 1. Explicit engine="pdflatex" must persist to .rebuttal_todo.json and show in compiling/error states
        st1 = app.trigger_compile("m1", engine="pdflatex")
        assert st1["state"] == "compiling"
        assert st1["engine"] == "pdflatex"
        assert st1["log_tail"] == ""
        assert st1["errors"] == []
        assert app.todo_mgr.load(ms_dir)["engine"] == "pdflatex"

        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            cur = app.coordinator.get_status("m1")
            if cur["state"] == "error":
                break
            time.sleep(0.03)
        err1 = app.coordinator.get_status("m1")
        assert err1["state"] == "error"
        assert err1["engine"] == "pdflatex"
        assert "STALE_LOG_MARKER_1" in err1["log_tail"]

        # 2. Second compile must immediately clear stale log_tail & errors in "compiling" state
        st2 = app.trigger_compile("m1")
        assert st2["state"] == "compiling"
        assert st2["engine"] == "pdflatex"
        assert st2["log_tail"] == ""
        assert st2["errors"] == []
    finally:
        app.stop()


def test_sanitize_latexdiff_unwraps_cmidrule_and_multicolumn() -> None:
    from diff_engine import _sanitize_latexdiff_output

    broken = (
        "\\DIFdelbeginFL \\DIFdelFL{Method}\\DIFdelendFL & "
        "\\DIFdelbeginFL \\DIFdelFL{Single R1 }\\DIFdelendFL \\DIFaddbeginFL \\multicolumn{3}{c}{\\DIFaddFL{Confirmation ($n=133$)}} \\DIFaddendFL \\\\\n"
        "\\cmidrule\\DIFaddFL{(lr)}{\\DIFaddFL{2-4}}\\cmidrule\\DIFaddFL{(lr)}{\\DIFaddFL{5-7}}\n"
    )
    fixed = _sanitize_latexdiff_output(broken)
    assert "& \\multicolumn{3}{c}{" in fixed
    assert "\\cmidrule(lr){2-4}\\cmidrule(lr){5-7}" in fixed


def test_compile_manuscript_diff_retries_with_safe_tables_on_table_error(tmp_path: Path, monkeypatch) -> None:
    from diff_engine import CompileError, run_compile_job
    from scanner import WorkspacePaths, scan_workspace

    repo = tmp_path / "repo"
    ms_dir = repo / "docs" / "manuscripts" / "m1"
    arch_dir = repo / "docs" / "manuscripts" / "_archive" / "v1"
    ms_dir.mkdir(parents=True)
    arch_dir.mkdir(parents=True)
    tex_src = "\\documentclass{article}\n\\begin{document}\nHello world.\n\\end{document}\n"
    (ms_dir / "main.tex").write_text(tex_src, encoding="utf-8")
    (arch_dir / "main.tex").write_text(tex_src, encoding="utf-8")

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    safe_calls: list[bool] = []

    def fake_gen_diff(flat_old: Path, flat_new: Path, diff_tex: Path, _settings: dict, safe_tables: bool = False) -> None:
        safe_calls.append(bool(safe_tables))
        diff_tex.write_text("% safe=" + str(safe_tables), encoding="utf-8")

    def fake_compile(tex_file: Path, engine: str, _settings: dict | None = None) -> Path:
        if tex_file.name == "diff.tex" and "% safe=False" in tex_file.read_text(encoding="utf-8"):
            raise CompileError("Simulated table \\omit error", errors=[{"file": "diff.tex", "line": 10, "message": "Misplaced \\omit."}], engine=engine)
        out = tex_file.with_suffix(".pdf")
        out.write_bytes(b"%PDF-1.4\n")
        return out

    monkeypatch.setattr("diff_engine.generate_latexdiff", fake_gen_diff)
    monkeypatch.setattr("diff_engine.compile_tex_file", fake_compile)

    ws_dict = scan_workspace(str(repo))
    ws = WorkspacePaths(
        project_root=Path(ws_dict["project_root"]),
        manuscripts_dir=Path(ws_dict["manuscripts_dir"]),
        git_root=None,
    )
    res = run_compile_job(
        ws=ws,
        manuscript_name="m1",
        baseline={"type": "archive", "ref": "v1"},
        compiler_settings={},
    )
    assert safe_calls == [False, True]
    assert Path(res["diff_pdf"]).is_file()

