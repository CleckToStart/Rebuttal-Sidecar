"""Tests for atomic .rebuttal_todo.json CRUD and response export."""

from pathlib import Path

from todo_manager import TODO_FILENAME, TodoManager


def test_todo_crud_atomic_write_and_export(tmp_path: Path) -> None:
    mgr = TodoManager()
    initial = mgr.load(tmp_path)
    assert initial == {
        "manuscript": tmp_path.name,
        "active_baseline": None,
        "engine": "auto",
        "items": [],
    }

    doc = mgr.add_item(
        tmp_path,
        {
            "reviewer": "Reviewer #1",
            "summary": "Add ablation table",
            "target_location": "Section 4.3, Page 6",
            "response_draft": "We added Table 3.",
        },
    )
    assert len(doc["items"]) == 1
    assert doc["items"][0]["id"] == "R1-C1"
    assert (tmp_path / TODO_FILENAME).is_file()
    assert not (tmp_path / f"{TODO_FILENAME}.tmp").exists()
    assert mgr.was_written_recently(tmp_path / TODO_FILENAME)

    doc = mgr.update_item(tmp_path, "R1-C1", {"status": "agent_done"})
    assert doc["items"][0]["status"] == "agent_done"

    doc = mgr.set_preferences(
        tmp_path,
        active_baseline={"type": "git", "ref": "v1-sub"},
        engine="xelatex",
    )
    assert doc["active_baseline"] == {"type": "git", "ref": "v1-sub"}
    assert doc["engine"] == "xelatex"

    md = mgr.export_response_letter(tmp_path, fmt="md")
    assert "## Reviewer #1" in md
    assert "### [R1-C1] Add ablation table" in md
    assert "We added Table 3." in md

    tex = mgr.export_response_letter(tmp_path, fmt="tex")
    assert "\\subsection*{Reviewer \\#1}" in tex
    assert "\\paragraph{[R1-C1] Add ablation table" in tex

    doc = mgr.delete_item(tmp_path, "R1-C1")
    assert doc["items"] == []


def test_export_tex_escapes_special_chars_without_double_escaping(tmp_path: Path) -> None:
    mgr = TodoManager()
    mgr.add_item(
        tmp_path,
        {
            "reviewer": "Reviewer #2",
            "summary": "Check 50% gain in sections/01_introduction.tex & W1-FIG",
            "target_location": "sections/01_introduction.tex, Fig_2",
            "response_draft": "We updated sections/01_introduction.tex (cost $10 & +12%). Already escaped: \\_ok\\%.",
        },
    )
    tex = mgr.export_response_letter(tmp_path, fmt="tex")
    assert "\\subsection*{Reviewer \\#2}" in tex
    assert "sections/01\\_introduction.tex" in tex
    assert "50\\% gain" in tex
    assert "\\& W1-FIG" in tex
    assert "Fig\\_2" in tex
    assert "\\$10 \\& +12\\%" in tex
    assert "\\_ok\\%." in tex
    assert "\\\\_ok" not in tex
    assert "\\\\%" not in tex
