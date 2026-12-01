"""End-to-end HTTP/SSE integration tests for the Patent Management workbench endpoints."""

import json
import urllib.request
from pathlib import Path

from config import AppConfig
from server import SidecarApp


def test_patent_workbench_full_http_lifecycle(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    cfg = AppConfig(tmp_path / "cfg.json")
    app = SidecarApp(config=cfg)
    port = app.start(port=0)
    base = f"http://127.0.0.1:{port}"

    try:
        # 1. Switch top-level workbench and verify persistence
        req_wb = urllib.request.Request(
            f"{base}/api/workbench",
            data=json.dumps({"workbench": "patent"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="PUT",
        )
        wb_res = json.loads(urllib.request.urlopen(req_wb, timeout=3).read().decode("utf-8"))
        assert wb_res["active_workbench"] == "patent"

        # 2. Load built-in demo patent
        req_demo = urllib.request.Request(f"{base}/api/patents/demo", data=b"{}", method="POST")
        state = json.loads(urllib.request.urlopen(req_demo, timeout=10).read().decode("utf-8"))
        assert state["meta"]["patent_type"] == "invention"
        assert len(state["snapshots"]) >= 2
        assert len(state["figures"]) == 1
        assert len(state["alerts"]) >= 1

        # 3. Preview agency .docx with Word track changes & comments
        doc_res = json.loads(
            urllib.request.urlopen(f"{base}/api/patents/document?rel=submissions/%E4%BB%A3%E7%90%86%E4%BF%AE%E6%94%B9%E7%A8%BF_v2.docx", timeout=5)
            .read()
            .decode("utf-8")
        )
        assert doc_res["has_redlines"] is True
        assert len(doc_res["comments"]) >= 2

        # 4. Cross-version diff between snapshot v1 and current disclosure.md
        diff_res = json.loads(
            urllib.request.urlopen(
                f"{base}/api/patents/diff?left_rel=disclosure.md&left_rev=v1-%E4%BA%A4%E5%BA%95%E5%88%9D%E7%A8%BF&right_rel=disclosure.md",
                timeout=5,
            )
            .read()
            .decode("utf-8")
        )
        assert diff_res["summary"]["changed"] >= 1

        # 5. Export disclosure.md -> submissions/test_export.docx
        req_exp = urllib.request.Request(
            f"{base}/api/patents/export-docx",
            data=json.dumps({"filename": "test_export.docx", "snapshot": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        exp_res = json.loads(urllib.request.urlopen(req_exp, timeout=10).read().decode("utf-8"))
        assert exp_res["exported_rel"] == "submissions/test_export.docx"

        # 6. Import Word comments to fuzzy feedback + add raw batch + export reply sheet
        req_raw = urllib.request.Request(
            f"{base}/api/patents/feedback/raw",
            data=json.dumps({"source_label": "审查员电话", "raw_text": "附图102标号需再核实"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        raw_res = json.loads(urllib.request.urlopen(req_raw, timeout=3).read().decode("utf-8"))
        assert len(raw_res["feedback"]["raw_batches"]) >= 2

        reply = json.loads(
            urllib.request.urlopen(f"{base}/api/patents/feedback/export?format=md", timeout=3).read().decode("utf-8")
        )
        assert "专利代理沟通确认单" in reply["content"]

        # 7. Figure image streaming & numeral consistency check
        with urllib.request.urlopen(f"{base}/api/patents/figures/fig1_architecture.png", timeout=3) as img_resp:
            assert img_resp.status == 200
            assert img_resp.read(4) == b"\x89PNG"

        chk = json.loads(urllib.request.urlopen(f"{base}/api/patents/numerals/check", timeout=3).read().decode("utf-8"))
        assert len(chk["items"]) == 3
    finally:
        app.stop()


def test_custom_save_as_exports_and_dialog_cancellation(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    paper_dir = tmp_path / "ws" / "docs" / "manuscripts" / "m1"
    paper_dir.mkdir(parents=True)
    (paper_dir / "main.tex").write_text("\\documentclass{article}\n\\begin{document}Hi\\end{document}\n", encoding="utf-8")

    cfg = AppConfig(tmp_path / "cfg_export.json")
    app = SidecarApp(config=cfg, initial_workspace=str(tmp_path / "ws"))
    app.todo_mgr.add_item(paper_dir, {"reviewer": "Reviewer #1", "summary": "Fix typo", "response_draft": "Fixed."})
    port = app.start(port=0)
    base = f"http://127.0.0.1:{port}"

    def _post(path: str, body: dict) -> dict:
        req = urllib.request.Request(
            f"{base}{path}",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        return json.loads(urllib.request.urlopen(req, timeout=10).read().decode("utf-8"))

    try:
        # 1. Load demo patent
        _post("/api/patents/demo", {})

        # 2. Custom explicit output_path outside patent folder
        custom_dir = tmp_path / "UserChosenExports"
        custom_docx = custom_dir / "custom_disclosure"
        res_doc = _post("/api/patents/export-docx", {"output_path": str(custom_docx), "snapshot": True})
        assert res_doc["cancelled"] is False
        assert Path(res_doc["exported_path"]).name == "custom_disclosure.docx"
        assert Path(res_doc["exported_path"]).is_file()

        # 3. Mocked save_dialog_fn returning None -> clean cancellation
        app.save_dialog_fn = lambda **kwargs: None
        res_cancel = _post("/api/patents/export-docx", {"pick_save_path": True})
        assert res_cancel == {"cancelled": True}

        # 4. Mocked save_dialog_fn choosing custom path for reply Word + MD + rebuttal letter
        picked_reply_docx = custom_dir / "reply_custom.docx"
        app.save_dialog_fn = lambda **kwargs: str(picked_reply_docx)
        res_reply = _post("/api/patents/feedback/export", {"format": "docx", "pick_save_path": True})
        assert res_reply["cancelled"] is False and picked_reply_docx.is_file()

        picked_reply_md = custom_dir / "reply_custom.md"
        app.save_dialog_fn = lambda **kwargs: str(picked_reply_md)
        res_reply_md = _post("/api/patents/feedback/export", {"format": "md", "pick_save_path": True})
        assert res_reply_md["cancelled"] is False and "专利代理沟通确认单" in picked_reply_md.read_text(encoding="utf-8")

        picked_letter = custom_dir / "letter_custom.md"
        app.save_dialog_fn = lambda **kwargs: str(picked_letter)
        res_letter = _post("/api/todos/export/save", {"manuscript": "m1", "format": "md", "pick_save_path": True})
        assert res_letter["cancelled"] is False and "Fix typo" in picked_letter.read_text(encoding="utf-8")
    finally:
        app.stop()
