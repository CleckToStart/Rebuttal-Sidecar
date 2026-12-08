"""Application configuration persistence (%APPDATA%/RebuttalSidecar/config.json)."""

from __future__ import annotations

import json
import os
import sys
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

APP_VERSION = "1.2.1"
GITHUB_REPO = "CleckToStart/Rebuttal-Sidecar"

VALID_ENGINES = ("auto", "xelatex", "pdflatex", "lualatex")
VALID_RECIPES = ("auto", "latexmk", "engine_bibtex", "engine_biber", "engine_only")
VALID_MODULES = ("paper", "patent")
DEFAULT_MODULE_PREFS = {"paper": True, "patent": True}
MAX_HISTORY = 25


def default_features_path() -> Path:
    """Locate the installer-written features.json next to the executable or repo root."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "features.json"
    return Path(__file__).resolve().parent.parent / "features.json"


def _normalize_module_prefs(raw: dict | None) -> dict:
    if not isinstance(raw, dict):
        return dict(DEFAULT_MODULE_PREFS)
    prefs = {
        "paper": bool(raw.get("paper", True)),
        "patent": bool(raw.get("patent", True)),
    }
    if not prefs["paper"] and not prefs["patent"]:
        return dict(DEFAULT_MODULE_PREFS)
    return prefs


def load_installed_features(features_path: Path | None = None, cli_modules: str = "") -> dict:
    """Resolve installed/allowed feature modules from CLI override or installer features.json."""
    cli = str(cli_modules or "").strip().lower()
    if cli:
        tokens = [t.strip() for t in cli.split(",") if t.strip() in VALID_MODULES]
        if tokens:
            return {
                "paper": "paper" in tokens,
                "patent": "patent" in tokens,
                "installed_via": "cli",
            }

    path = features_path or default_features_path()
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raw = None
        if isinstance(raw, dict):
            paper = bool(raw.get("paper", True))
            patent = bool(raw.get("patent", True))
            if not paper and not patent:
                paper = True
                patent = True
            return {
                "paper": paper,
                "patent": patent,
                "installed_via": str(raw.get("installed_via") or "installer"),
            }

    return {"paper": True, "patent": True, "installed_via": "default"}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sort_history(items: list[dict]) -> list[dict]:
    pinned = [item for item in items if item.get("pinned")]
    regular = [item for item in items if not item.get("pinned")]
    return (pinned + regular)[:MAX_HISTORY]


def _normalize_history_item(raw: dict) -> dict | None:
    path_str = str(raw.get("path", "")).strip()
    if not path_str:
        return None
    p = Path(path_str)
    return {
        "path": path_str,
        "name": str(raw.get("name") or p.name or path_str),
        "last_manuscript": str(raw.get("last_manuscript", "")),
        "manuscript_count": max(0, int(raw.get("manuscript_count", 0))),
        "pinned": bool(raw.get("pinned", False)),
        "updated_at": str(raw.get("updated_at") or _utc_now_iso()),
    }

DEFAULT_COMPILER_SETTINGS: dict = {
    "auto_compile": False,
    "debounce_ms": 800,
    "tex_bin_dir": "",
    "perl_path": "",
    "default_engine": "auto",
    "recipe": "auto",
    "extra_args": "",
    "compile_timeout": 180,
    "miktex_auto_install": False,
}

DEFAULT_REMINDER_SETTINGS: dict = {
    "advance_days": 30,
    "task_enabled": False,
    "daily_time": "09:30",
    "last_notified": {},
    "smtp": {
        "enabled": False,
        "host": "",
        "port": 465,
        "ssl": True,
        "username": "",
        "password": "",
        "to_email": "",
    },
}

DEFAULT_MCP_SETTINGS: dict = {
    "enabled": True,
    "fixed_port": 0,
    "require_auth": False,
    "auth_token": "",
}

DEFAULT_TERMINAL_SETTINGS: dict = {
    "shell": "auto",
    "presets": [
        {"id": "claude", "label": "Claude Code", "command": "claude"},
        {"id": "codex", "label": "Codex CLI", "command": "codex"},
        {"id": "gemini", "label": "Gemini CLI", "command": "gemini"},
    ],
}

VALID_TERMINAL_SHELLS = ("auto", "pwsh", "powershell", "cmd")
VALID_CLOSE_ACTIONS = ("ask", "minimize", "exit")

WINDOWS_RUN_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
WINDOWS_RUN_VALUE_NAME = "RebuttalSidecar"


def _autostart_command_line() -> str:
    """Resolve the executable command stored in HKCU Run when auto-start is enabled."""
    exe = Path(sys.executable).resolve()
    if getattr(sys, "frozen", False) or exe.name.lower().startswith("rebuttalsidecar"):
        return f'"{exe}"'
    main_script = Path(__file__).resolve().parent / "main.py"
    pythonw = exe.with_name("pythonw.exe")
    runner = pythonw if pythonw.is_file() else exe
    return f'"{runner}" "{main_script}"'


def get_windows_autostart_enabled(
    subkey: str = WINDOWS_RUN_SUBKEY,
    value_name: str = WINDOWS_RUN_VALUE_NAME,
) -> bool:
    """Return True if the current-user Windows Startup Run entry is configured."""
    if os.name != "nt":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, value_name)
            return bool(str(value or "").strip())
    except FileNotFoundError:
        return False
    except OSError:
        return False


def set_windows_autostart(
    enabled: bool,
    command: str | None = None,
    subkey: str = WINDOWS_RUN_SUBKEY,
    value_name: str = WINDOWS_RUN_VALUE_NAME,
) -> dict:
    """Enable or disable per-user Windows auto-start purely via in-process winreg (no reg.exe/PowerShell)."""
    if os.name != "nt":
        return {"enabled": False, "supported": False, "command": "", "message": "仅支持 Windows 开机自启"}

    import winreg

    flag = bool(enabled)
    if flag:
        cmd = str(command or _autostart_command_line()).strip()
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, cmd)
        return {"enabled": True, "supported": True, "command": cmd, "message": "已开启开机自动启动"}

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_SET_VALUE) as key:
            try:
                winreg.DeleteValue(key, value_name)
            except FileNotFoundError:
                pass
    except FileNotFoundError:
        pass
    return {"enabled": False, "supported": True, "command": "", "message": "已关闭开机自动启动"}


def _normalize_patent_history_item(raw: dict) -> dict | None:
    path_str = str(raw.get("path", "")).strip()
    if not path_str:
        return None
    p = Path(path_str)
    return {
        "path": path_str,
        "name": str(raw.get("name") or p.name or path_str),
        "patent_type": str(raw.get("patent_type") or "invention"),
        "stage": str(raw.get("stage") or "drafting"),
        "pinned": bool(raw.get("pinned", False)),
        "reminder_enabled": bool(raw.get("reminder_enabled", True)),
        "updated_at": str(raw.get("updated_at") or _utc_now_iso()),
    }


def _normalize_reminders(raw: dict | None) -> dict:
    merged = deepcopy(DEFAULT_REMINDER_SETTINGS)
    if not raw:
        return merged
    if "advance_days" in raw:
        merged["advance_days"] = max(1, min(180, int(raw["advance_days"])))
    if "task_enabled" in raw:
        merged["task_enabled"] = bool(raw["task_enabled"])
    if "daily_time" in raw:
        val = str(raw["daily_time"]).strip()
        if len(val) == 5 and val[2] == ":":
            merged["daily_time"] = val
    if isinstance(raw.get("last_notified"), dict):
        merged["last_notified"] = {str(k): str(v) for k, v in raw["last_notified"].items()}
    if isinstance(raw.get("smtp"), dict):
        s_in = raw["smtp"]
        smtp = merged["smtp"]
        if "enabled" in s_in:
            smtp["enabled"] = bool(s_in["enabled"])
        for key in ("host", "username", "password", "to_email"):
            if key in s_in:
                smtp[key] = str(s_in[key]).strip()
        if "port" in s_in:
            smtp["port"] = max(1, min(65535, int(s_in["port"])))
        if "ssl" in s_in:
            smtp["ssl"] = bool(s_in["ssl"])
    return merged


def default_config_path() -> Path:
    base = Path(os.environ.get("APPDATA") or Path.home())
    return base / "RebuttalSidecar" / "config.json"


def _normalize_compiler(raw: dict | None) -> dict:
    merged = dict(DEFAULT_COMPILER_SETTINGS)
    if not raw:
        return merged

    if "auto_compile" in raw:
        merged["auto_compile"] = bool(raw["auto_compile"])
    if "debounce_ms" in raw:
        merged["debounce_ms"] = max(200, min(10000, int(raw["debounce_ms"])))
    if "tex_bin_dir" in raw:
        merged["tex_bin_dir"] = str(raw["tex_bin_dir"]).strip()
    if "perl_path" in raw:
        merged["perl_path"] = str(raw["perl_path"]).strip()
    if raw.get("default_engine") in VALID_ENGINES:
        merged["default_engine"] = raw["default_engine"]
    if raw.get("recipe") in VALID_RECIPES:
        merged["recipe"] = raw["recipe"]
    if "extra_args" in raw:
        merged["extra_args"] = str(raw["extra_args"]).strip()
    if "compile_timeout" in raw:
        merged["compile_timeout"] = max(30, min(900, int(raw["compile_timeout"])))
    if "miktex_auto_install" in raw:
        merged["miktex_auto_install"] = bool(raw["miktex_auto_install"])
    return merged


def _normalize_mcp(raw: dict | None) -> dict:
    merged = dict(DEFAULT_MCP_SETTINGS)
    if not raw:
        return merged
    if "enabled" in raw:
        merged["enabled"] = bool(raw["enabled"])
    if "fixed_port" in raw:
        try:
            port = int(raw["fixed_port"])
        except (TypeError, ValueError):
            port = 0
        merged["fixed_port"] = port if 1024 <= port <= 65535 else 0
    if "require_auth" in raw:
        merged["require_auth"] = bool(raw["require_auth"])
    if "auth_token" in raw:
        merged["auth_token"] = str(raw["auth_token"]).strip()
    return merged


def _normalize_terminal(raw: dict | None) -> dict:
    merged = deepcopy(DEFAULT_TERMINAL_SETTINGS)
    if not raw:
        return merged
    if raw.get("shell") in VALID_TERMINAL_SHELLS:
        merged["shell"] = raw["shell"]
    if isinstance(raw.get("presets"), list):
        clean: list[dict] = []
        seen_ids: set[str] = set()
        for idx, item in enumerate(raw["presets"]):
            if not isinstance(item, dict):
                continue
            label = str(item.get("label", "")).strip()
            cmd = str(item.get("command", "")).strip()
            if not label or not cmd:
                continue
            pid = str(item.get("id") or f"preset_{idx + 1}").strip()
            if pid in seen_ids:
                pid = f"{pid}_{idx + 1}"
            seen_ids.add(pid)
            clean.append({"id": pid, "label": label, "command": cmd})
        merged["presets"] = clean
    return merged


class AppConfig:
    """Manages persistent user settings and recent workspaces."""

    def __init__(
        self,
        path: Path | None = None,
        features_path: Path | None = None,
        cli_modules: str = "",
    ) -> None:
        self.path = path or default_config_path()
        self.installed_features = load_installed_features(features_path=features_path, cli_modules=cli_modules)
        self.data = self._load()

    def _load(self) -> dict:
        default = {
            "active_workbench": "paper",
            "close_action": "ask",
            "auto_check_update": True,
            "auto_start": False,
            "modules": dict(DEFAULT_MODULE_PREFS),
            "last_workspace": "",
            "recent_workspaces": [],
            "workspace_history": [],
            "last_patent": "",
            "patent_history": [],
            "compiler": dict(DEFAULT_COMPILER_SETTINGS),
            "reminders": deepcopy(DEFAULT_REMINDER_SETTINGS),
            "mcp": dict(DEFAULT_MCP_SETTINGS),
            "terminal": deepcopy(DEFAULT_TERMINAL_SETTINGS),
        }
        if not self.path.exists():
            return default
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return default

        history: list[dict] = []
        raw_history = raw.get("workspace_history")
        if isinstance(raw_history, list):
            for entry in raw_history:
                if isinstance(entry, dict):
                    norm = _normalize_history_item(entry)
                    if norm:
                        history.append(norm)
        else:
            for p in raw.get("recent_workspaces", []):
                norm = _normalize_history_item({"path": str(p)})
                if norm:
                    history.append(norm)

        pat_history: list[dict] = []
        if isinstance(raw.get("patent_history"), list):
            for entry in raw["patent_history"]:
                if isinstance(entry, dict):
                    norm = _normalize_patent_history_item(entry)
                    if norm:
                        pat_history.append(norm)

        history = _sort_history(history)
        pat_history = _sort_history(pat_history)
        wb = str(raw.get("active_workbench", "paper"))
        ca = str(raw.get("close_action", "ask")).strip().lower()
        return {
            "active_workbench": wb if wb in ("paper", "patent") else "paper",
            "close_action": ca if ca in VALID_CLOSE_ACTIONS else "ask",
            "auto_check_update": bool(raw.get("auto_check_update", True)),
            "auto_start": bool(raw.get("auto_start", False)),
            "modules": _normalize_module_prefs(raw.get("modules")),
            "last_workspace": str(raw.get("last_workspace", "")),
            "recent_workspaces": [item["path"] for item in history][:10],
            "workspace_history": history,
            "last_patent": str(raw.get("last_patent", "")),
            "patent_history": pat_history,
            "compiler": _normalize_compiler(raw.get("compiler")),
            "reminders": _normalize_reminders(raw.get("reminders")),
            "mcp": _normalize_mcp(raw.get("mcp")),
            "terminal": _normalize_terminal(raw.get("terminal")),
        }

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.data["recent_workspaces"] = [item["path"] for item in self.data["workspace_history"]][:10]
        tmp_path = self.path.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp_path, self.path)

    @property
    def compiler(self) -> dict:
        return deepcopy(self.data["compiler"])

    @property
    def last_workspace(self) -> str:
        return self.data["last_workspace"]

    @property
    def recent_workspaces(self) -> list[str]:
        return [item["path"] for item in self.data["workspace_history"][:10]]

    @property
    def workspace_history(self) -> list[dict]:
        return deepcopy(self.data["workspace_history"])

    def get_last_manuscript(self, workspace_path: str) -> str:
        normalized = str(Path(workspace_path).resolve()).lower()
        for item in self.data["workspace_history"]:
            if item["path"].lower() == normalized:
                return item.get("last_manuscript", "")
        return ""

    def record_workspace(
        self,
        workspace_path: str,
        manuscript_count: int = 0,
        active_manuscript: str = "",
        custom_name: str = "",
    ) -> None:
        normalized = str(Path(workspace_path).resolve())
        existing = next(
            (item for item in self.data["workspace_history"] if item["path"].lower() == normalized.lower()),
            None,
        )
        others = [item for item in self.data["workspace_history"] if item["path"].lower() != normalized.lower()]
        resolved_name = custom_name.strip() or (existing["name"] if existing else (Path(normalized).name or normalized))
        entry = {
            "path": normalized,
            "name": resolved_name,
            "last_manuscript": active_manuscript or (existing["last_manuscript"] if existing else ""),
            "manuscript_count": manuscript_count,
            "pinned": bool(existing["pinned"]) if existing else False,
            "updated_at": _utc_now_iso(),
        }
        self.data["last_workspace"] = normalized
        self.data["workspace_history"] = _sort_history([entry, *others])
        self.save()

    def rename_workspace(self, workspace_path: str, new_name: str) -> list[dict]:
        clean = new_name.strip()
        if not clean:
            return self.workspace_history
        normalized = str(Path(workspace_path).resolve()).lower()
        for item in self.data["workspace_history"]:
            if item["path"].lower() == normalized:
                item["name"] = clean
                item["updated_at"] = _utc_now_iso()
                self.save()
                break
        return self.workspace_history

    def set_workspace(self, workspace_path: str) -> None:
        self.record_workspace(workspace_path)

    def set_last_manuscript(self, workspace_path: str, manuscript_name: str) -> None:
        normalized = str(Path(workspace_path).resolve()).lower()
        for item in self.data["workspace_history"]:
            if item["path"].lower() == normalized:
                item["last_manuscript"] = manuscript_name
                item["updated_at"] = _utc_now_iso()
                self.save()
                return

    def set_workspace_pinned(self, workspace_path: str, pinned: bool) -> list[dict]:
        normalized = str(Path(workspace_path).resolve()).lower()
        for item in self.data["workspace_history"]:
            if item["path"].lower() == normalized:
                item["pinned"] = bool(pinned)
                break
        self.data["workspace_history"] = _sort_history(self.data["workspace_history"])
        self.save()
        return self.workspace_history

    def remove_workspace(self, workspace_path: str) -> list[dict]:
        normalized = str(Path(workspace_path).resolve()).lower()
        self.data["workspace_history"] = [
            item for item in self.data["workspace_history"] if item["path"].lower() != normalized
        ]
        if self.data["last_workspace"].lower() == normalized:
            self.data["last_workspace"] = self.data["workspace_history"][0]["path"] if self.data["workspace_history"] else ""
        self.save()
        return self.workspace_history

    def update_compiler(self, patch: dict) -> dict:
        combined = dict(self.data["compiler"])
        combined.update(patch)
        self.data["compiler"] = _normalize_compiler(combined)
        self.save()
        return self.compiler

    @property
    def module_prefs(self) -> dict:
        return dict(self.data.get("modules") or DEFAULT_MODULE_PREFS)

    @property
    def effective_modules(self) -> dict:
        inst = {
            "paper": bool(self.installed_features.get("paper", True)),
            "patent": bool(self.installed_features.get("patent", True)),
        }
        prefs = self.module_prefs
        eff = {
            "paper": inst["paper"] and bool(prefs.get("paper", True)),
            "patent": inst["patent"] and bool(prefs.get("patent", True)),
        }
        if not eff["paper"] and not eff["patent"]:
            return inst
        return eff

    def is_module_installed(self, name: str) -> bool:
        return name in VALID_MODULES and bool(self.installed_features.get(name, True))

    def is_module_enabled(self, name: str) -> bool:
        return name in VALID_MODULES and bool(self.effective_modules.get(name, False))

    def get_features_payload(self) -> dict:
        return {
            "installed": {
                "paper": bool(self.installed_features.get("paper", True)),
                "patent": bool(self.installed_features.get("patent", True)),
            },
            "prefs": self.module_prefs,
            "enabled": self.effective_modules,
            "installed_via": str(self.installed_features.get("installed_via") or "default"),
        }

    def set_module_prefs(self, patch: dict) -> dict:
        current = self.module_prefs
        updated = {
            "paper": bool(patch["paper"]) if "paper" in patch else current["paper"],
            "patent": bool(patch["patent"]) if "patent" in patch else current["patent"],
        }
        for mod in VALID_MODULES:
            if mod in patch and updated[mod] and not self.is_module_installed(mod):
                raise ValueError("该模块未在安装包中勾选安装，请重新运行安装包勾选对应组件。")
        eff = {
            "paper": self.is_module_installed("paper") and updated["paper"],
            "patent": self.is_module_installed("patent") and updated["patent"],
        }
        if not eff["paper"] and not eff["patent"]:
            raise ValueError("至少需要保持一个功能模块处于启用状态。")
        self.data["modules"] = updated
        if not eff.get(self.data.get("active_workbench", "paper"), False):
            self.data["active_workbench"] = "paper" if eff["paper"] else "patent"
        self.save()
        return self.get_features_payload()

    @property
    def active_workbench(self) -> str:
        wb = self.data.get("active_workbench", "paper")
        eff = self.effective_modules
        if wb in VALID_MODULES and eff.get(wb):
            return wb
        return "paper" if eff.get("paper") else "patent"

    def set_active_workbench(self, workbench: str) -> str:
        wb = workbench if workbench in ("paper", "patent") else "paper"
        if not self.is_module_enabled(wb):
            raise ValueError("该功能模块当前未启用或未安装。")
        self.data["active_workbench"] = wb
        self.save()
        return wb

    @property
    def close_action(self) -> str:
        val = str(self.data.get("close_action", "ask")).strip().lower()
        return val if val in VALID_CLOSE_ACTIONS else "ask"

    def set_close_action(self, action: str) -> str:
        clean = str(action or "ask").strip().lower()
        val = clean if clean in VALID_CLOSE_ACTIONS else "ask"
        self.data["close_action"] = val
        self.save()
        return val

    @property
    def auto_check_update(self) -> bool:
        return bool(self.data.get("auto_check_update", True))

    def set_auto_check_update(self, enabled: bool) -> bool:
        val = bool(enabled)
        self.data["auto_check_update"] = val
        self.save()
        return val

    @property
    def auto_start(self) -> bool:
        return bool(self.data.get("auto_start", False))

    def set_auto_start(self, enabled: bool) -> bool:
        val = bool(enabled)
        self.data["auto_start"] = val
        self.save()
        return val

    @property
    def last_patent(self) -> str:
        return self.data["last_patent"]

    @property
    def patent_history(self) -> list[dict]:
        return deepcopy(self.data["patent_history"])

    def record_patent(
        self,
        patent_path: str,
        name: str = "",
        patent_type: str = "invention",
        stage: str = "drafting",
    ) -> list[dict]:
        normalized = str(Path(patent_path).resolve())
        existing = next(
            (i for i in self.data["patent_history"] if i["path"].lower() == normalized.lower()),
            None,
        )
        others = [i for i in self.data["patent_history"] if i["path"].lower() != normalized.lower()]
        resolved_name = name.strip() or (existing["name"] if existing else (Path(normalized).name or normalized))
        entry = {
            "path": normalized,
            "name": resolved_name,
            "patent_type": patent_type or (existing["patent_type"] if existing else "invention"),
            "stage": stage or (existing["stage"] if existing else "drafting"),
            "pinned": bool(existing["pinned"]) if existing else False,
            "reminder_enabled": bool(existing.get("reminder_enabled", True)) if existing else True,
            "updated_at": _utc_now_iso(),
        }
        self.data["last_patent"] = normalized
        self.data["patent_history"] = _sort_history([entry, *others])
        self.save()
        return self.patent_history

    def rename_patent(self, patent_path: str, new_name: str) -> list[dict]:
        clean = new_name.strip()
        if not clean:
            return self.patent_history
        normalized = str(Path(patent_path).resolve()).lower()
        for item in self.data["patent_history"]:
            if item["path"].lower() == normalized:
                item["name"] = clean
                item["updated_at"] = _utc_now_iso()
                self.save()
                break
        return self.patent_history

    def set_patent_pinned(self, patent_path: str, pinned: bool) -> list[dict]:
        normalized = str(Path(patent_path).resolve()).lower()
        for item in self.data["patent_history"]:
            if item["path"].lower() == normalized:
                item["pinned"] = bool(pinned)
                break
        self.data["patent_history"] = _sort_history(self.data["patent_history"])
        self.save()
        return self.patent_history

    def set_patent_reminder_enabled(self, patent_path: str, enabled: bool) -> list[dict]:
        normalized = str(Path(patent_path).resolve()).lower()
        for item in self.data["patent_history"]:
            if item["path"].lower() == normalized:
                item["reminder_enabled"] = bool(enabled)
                break
        self.save()
        return self.patent_history

    def set_all_patent_reminders(self, enabled: bool) -> list[dict]:
        flag = bool(enabled)
        for item in self.data["patent_history"]:
            item["reminder_enabled"] = flag
        self.save()
        return self.patent_history

    def remove_patent(self, patent_path: str) -> list[dict]:
        normalized = str(Path(patent_path).resolve()).lower()
        self.data["patent_history"] = [
            i for i in self.data["patent_history"] if i["path"].lower() != normalized
        ]
        if self.data["last_patent"].lower() == normalized:
            self.data["last_patent"] = self.data["patent_history"][0]["path"] if self.data["patent_history"] else ""
        self.save()
        return self.patent_history

    @property
    def reminders(self) -> dict:
        return deepcopy(self.data["reminders"])

    def update_reminders(self, patch: dict) -> dict:
        combined = deepcopy(self.data["reminders"])
        if "smtp" in patch and isinstance(patch["smtp"], dict):
            smtp = dict(combined.get("smtp") or {})
            smtp.update(patch["smtp"])
            patch = {**patch, "smtp": smtp}
        combined.update(patch)
        self.data["reminders"] = _normalize_reminders(combined)
        self.save()
        return self.reminders

    @property
    def mcp(self) -> dict:
        return deepcopy(self.data["mcp"])

    def update_mcp(self, patch: dict) -> dict:
        combined = dict(self.data["mcp"])
        combined.update(patch or {})
        self.data["mcp"] = _normalize_mcp(combined)
        self.save()
        return self.mcp

    @property
    def terminal(self) -> dict:
        return deepcopy(self.data["terminal"])

    def update_terminal(self, patch: dict) -> dict:
        combined = deepcopy(self.data["terminal"])
        combined.update(patch or {})
        self.data["terminal"] = _normalize_terminal(combined)
        self.save()
        return self.terminal
