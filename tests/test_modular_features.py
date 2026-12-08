"""Regression tests for single-installer modular feature selection (paper / patent)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from config import AppConfig, load_installed_features
from patent_manager import ensure_demo_patent
from server import SidecarApp

REPO_ROOT = Path(__file__).resolve().parent.parent


def _http_json(url: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def _rpc(url: str, req_id: int, method: str, params: dict | None = None) -> dict:
    payload = {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}}
    code, res = _http_json(url, method="POST", body=payload)
    assert code == 200
    return res["result"]


def test_load_installed_features_and_config_constraints(tmp_path: Path) -> None:
    feat_path = tmp_path / "features.json"

    # Missing file falls back to both enabled
    assert load_installed_features(feat_path) == {"paper": True, "patent": True, "installed_via": "default"}

    # CLI override wins
    assert load_installed_features(feat_path, cli_modules="patent") == {
        "paper": False,
        "patent": True,
        "installed_via": "cli",
    }

    # Both false in file safely falls back to both true
    feat_path.write_text(json.dumps({"paper": False, "patent": False}), encoding="utf-8")
    assert load_installed_features(feat_path)["paper"] is True
    assert load_installed_features(feat_path)["patent"] is True

    # Paper-only installer manifest
    feat_path.write_text(json.dumps({"paper": True, "patent": False, "installed_via": "installer"}), encoding="utf-8")
    cfg = AppConfig(path=tmp_path / "config.json", features_path=feat_path)
    assert cfg.is_module_installed("paper") is True
    assert cfg.is_module_installed("patent") is False
    assert cfg.is_module_enabled("paper") is True
    assert cfg.is_module_enabled("patent") is False
    assert cfg.active_workbench == "paper"

    # Cannot enable uninstalled patent module or disable the sole remaining module
    with pytest.raises(ValueError):
        cfg.set_module_prefs({"patent": True})
    with pytest.raises(ValueError):
        cfg.set_module_prefs({"paper": False})


def test_paper_only_server_and_mcp_pruning(tmp_path: Path) -> None:
    feat_path = tmp_path / "features.json"
    feat_path.write_text(json.dumps({"paper": True, "patent": False}), encoding="utf-8")

    # Pre-seed config pointing to a real patent dir to prove paper-only ignores it
    seed_cfg = AppConfig(path=tmp_path / "config.json")
    demo_pat = ensure_demo_patent()
    seed_cfg.record_patent(str(demo_pat), name="Existing Patent")
    seed_cfg.set_active_workbench("patent")

    cfg = AppConfig(path=tmp_path / "config.json", features_path=feat_path)
    app = SidecarApp(config=cfg, enable_watchers=True)
    port = app.start(port=0)
    base = f"http://127.0.0.1:{port}"
    try:
        assert app.active_patent_dir == ""

        code, settings = _http_json(f"{base}/api/settings")
        assert code == 200
        assert settings["active_workbench"] == "paper"
        assert settings["features"]["enabled"] == {"paper": True, "patent": False}
        assert settings["patent_alerts"] == []

        code, wb_res = _http_json(f"{base}/api/workbench", method="PUT", body={"workbench": "patent"})
        assert code == 400
        assert "未启用" in wb_res["error"]

        code, pat_res = _http_json(f"{base}/api/patents/open", method="POST", body={"path": str(demo_pat)})
        assert code == 403

        tools = _rpc(f"{base}/mcp", 1, "tools/list")["tools"]
        tool_names = {t["name"] for t in tools}
        assert len(tools) == 16
        assert {"trigger_latex_compile", "read_research_doc", "save_research_doc", "get_bilingual_segments", "save_bilingual_translation", "link_review_diff_hunks", "audit_paper_insights", "resolve_insight_finding"} <= tool_names
        assert "get_patent_overview" not in tool_names
        open_proj = next(t for t in tools if t["name"] == "open_project")
        assert open_proj["inputSchema"]["properties"]["kind"]["enum"] == ["paper"]

        resources = _rpc(f"{base}/mcp", 2, "resources/list")["resources"]
        uris = {r["uri"] for r in resources}
        assert "sidecar://paper/todos" in uris
        assert "sidecar://patent/overview" not in uris

        blocked_call = _rpc(f"{base}/mcp", 3, "tools/call", {"name": "get_patent_overview", "arguments": {}})
        assert blocked_call["isError"] is True
    finally:
        app.stop()


def test_patent_only_and_live_module_toggling(tmp_path: Path) -> None:
    # 1) Patent-only via CLI override
    cfg_pat = AppConfig(path=tmp_path / "cfg_pat.json", cli_modules="patent")
    app_pat = SidecarApp(config=cfg_pat, enable_watchers=True)
    port = app_pat.start(port=0)
    base = f"http://127.0.0.1:{port}"
    try:
        code, ws_open = _http_json(f"{base}/api/workspace/demo", method="POST", body={})
        assert code == 403
        assert "未启用" in ws_open["error"]

        tools = _rpc(f"{base}/mcp", 1, "tools/list")["tools"]
        tool_names = {t["name"] for t in tools}
        assert len(tools) == 10
        assert "get_patent_overview" in tool_names
        assert "trigger_latex_compile" not in tool_names
        open_proj = next(t for t in tools if t["name"] == "open_project")
        assert open_proj["inputSchema"]["properties"]["kind"]["enum"] == ["patent"]

        blocked_call = _rpc(f"{base}/mcp", 2, "tools/call", {"name": "list_paper_manuscripts", "arguments": {}})
        assert blocked_call["isError"] is True
        blocked_doc_call = _rpc(f"{base}/mcp", 3, "tools/call", {"name": "read_research_doc", "arguments": {"key": "all"}})
        assert blocked_doc_call["isError"] is True
        blocked_bi_call = _rpc(f"{base}/mcp", 30, "tools/call", {"name": "get_bilingual_segments", "arguments": {}})
        assert blocked_bi_call["isError"] is True

        prompts = _rpc(f"{base}/mcp", 4, "prompts/list")["prompts"]
        assert prompts == []
        res_uris = {r["uri"] for r in _rpc(f"{base}/mcp", 5, "resources/list")["resources"]}
        assert not any(u.startswith("sidecar://skills/") for u in res_uris)
        code_p, err_p = _http_json(f"{base}/mcp", method="POST", body={"jsonrpc": "2.0", "id": 6, "method": "prompts/get", "params": {"name": "research-docs-workflow"}})
        assert code_p == 200 and err_p["error"]["code"] == -32602
    finally:
        app_pat.stop()

    # 2) Full installation supports live runtime toggling via Settings
    cfg_full = AppConfig(path=tmp_path / "cfg_full.json")
    app_full = SidecarApp(config=cfg_full, enable_watchers=False)
    port2 = app_full.start(port=0)
    base2 = f"http://127.0.0.1:{port2}"
    try:
        _http_json(f"{base2}/api/workbench", method="PUT", body={"workbench": "patent"})
        code, toggled = _http_json(f"{base2}/api/settings/modules", method="PUT", body={"patent": False})
        assert code == 200
        assert toggled["features"]["enabled"] == {"paper": True, "patent": False}
        assert toggled["active_workbench"] == "paper"

        # Disabling the last remaining module must fail cleanly
        code, fail_res = _http_json(f"{base2}/api/settings/modules", method="PUT", body={"paper": False})
        assert code == 400
        assert "至少" in fail_res["error"]

        # Re-enabling works cleanly and restores patent tool count
        code, restored = _http_json(f"{base2}/api/settings/modules", method="PUT", body={"patent": True})
        assert code == 200
        assert restored["features"]["enabled"] == {"paper": True, "patent": True}
        tools = _rpc(f"{base2}/mcp", 3, "tools/list")["tools"]
        assert len(tools) == 23
    finally:
        app_full.stop()


def test_inno_setup_iss_declares_modular_components() -> None:
    iss_text = (REPO_ROOT / "installer" / "RebuttalSidecar.iss").read_text(encoding="utf-8")
    for token in (
        "[Types]",
        'Name: "full"',
        'Name: "paper_only"',
        'Name: "patent_only"',
        "[Components]",
        'Name: "core"',
        'Name: "paper"',
        'Name: "patent"',
        r'Excludes: "web\pdfjs\*,skills\*"',
        r'Source: "{#SourceDir}\web\pdfjs\*"',
        r'Source: "{#SourceDir}\skills\*"',
        "features.json",
        "wpSelectComponents",
    ):
        assert token in iss_text, f"Missing modular installer directive in RebuttalSidecar.iss: {token}"
