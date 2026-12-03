"""Bundled Agent Skills discovery, MCP resource/prompt reading, and client sync."""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

SKILL_TARGET_SPECS: tuple[tuple[str, str, str | None], ...] = (
    ("claude", "Claude Code (全局)", "~/.claude/skills"),
    ("codex", "OpenAI Codex (全局)", "~/.agents/skills"),
    ("cursor", "Cursor (全局)", "~/.cursor/skills"),
    ("antigravity", "Antigravity / Gemini CLI (全局)", "~/.gemini/antigravity/skills"),
    ("project_claude", "当前项目 (.claude/skills)", None),
    ("project_agents", "当前项目 (.agents/skills)", None),
)

_FRONTMATTER_RE = re.compile(r"^---\r?\n(.*?)\r?\n---\r?\n(.*)$", re.DOTALL)
_NAME_RE = re.compile(r"^name:\s*(.+)$", re.MULTILINE)
_DESC_RE = re.compile(r"^description:\s*(.+)$", re.MULTILINE)


def resolve_skills_dir(skills_dir: Path | None = None) -> Path:
    """Locate bundled skills/ directory in source or frozen Nuitka builds."""
    if skills_dir is not None:
        return Path(skills_dir).resolve()
    if getattr(sys, "frozen", False):
        return (Path(sys.executable).resolve().parent / "skills").resolve()
    return (Path(__file__).resolve().parent.parent / "skills").resolve()


def _parse_frontmatter(text: str, fallback_name: str) -> tuple[str, str]:
    m = _FRONTMATTER_RE.match(text)
    if not m:
        return fallback_name, ""
    fm = m.group(1)
    nm = _NAME_RE.search(fm)
    dm = _DESC_RE.search(fm)
    name = nm.group(1).strip().strip('"').strip("'") if nm else fallback_name
    desc = dm.group(1).strip().strip('"').strip("'") if dm else ""
    return name or fallback_name, desc


def discover_skills(skills_dir: Path | None = None) -> list[dict]:
    """Return metadata for all bundled open-standard skills under skills/."""
    root = resolve_skills_dir(skills_dir)
    if not root.is_dir():
        return []
    items: list[dict] = []
    for sub in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if not sub.is_dir() or sub.name.startswith("."):
            continue
        skill_md = sub / "SKILL.md"
        if not skill_md.is_file():
            continue
        try:
            text = skill_md.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        name, desc = _parse_frontmatter(text, sub.name)
        items.append(
            {
                "name": name,
                "folder": sub.name,
                "description": desc,
                "dir": str(sub.resolve()),
                "skill_md": str(skill_md.resolve()),
                "has_assets": (sub / "assets").is_dir(),
            }
        )
    return items


def read_skill_markdown(skill_name: str, skills_dir: Path | None = None) -> dict:
    """Read full SKILL.md content for a named bundled skill."""
    clean = str(skill_name or "").strip()
    if not clean or "/" in clean or "\\" in clean or ".." in clean:
        raise ValueError(f"Invalid skill name: {skill_name}")
    root = resolve_skills_dir(skills_dir)
    candidates = [sub for sub in discover_skills(root) if sub["name"] == clean or sub["folder"] == clean]
    if not candidates:
        raise ValueError(f"Unknown skill: {clean}")
    meta = candidates[0]
    content = Path(meta["skill_md"]).read_text(encoding="utf-8", errors="replace")
    return {
        "name": meta["name"],
        "description": meta["description"],
        "path": meta["skill_md"],
        "content": content,
    }


def resolve_install_target(
    target_id: str,
    project_root: Path | None = None,
    custom_dir: Path | None = None,
) -> tuple[str, Path]:
    """Resolve destination skills directory for a supported AI client target."""
    if custom_dir is not None:
        return "custom", Path(custom_dir).expanduser().resolve()

    clean = str(target_id or "").strip()
    for tid, label, tmpl in SKILL_TARGET_SPECS:
        if tid != clean:
            continue
        if tmpl is not None:
            return label, Path(tmpl).expanduser().resolve()
        if project_root is None or not Path(project_root).is_dir():
            raise ValueError("请先在桌面端打开一个科研/论文项目目录后再执行项目级同步。")
        sub_rel = ".claude/skills" if tid == "project_claude" else ".agents/skills"
        return label, (Path(project_root).resolve() / sub_rel)

    raise ValueError(f"Unsupported skill target: {target_id}")


def get_skill_install_status(
    skills_dir: Path | None = None,
    project_root: Path | None = None,
) -> dict:
    """Return bundled skill list plus sync status for each AI client target."""
    skills = discover_skills(skills_dir)
    total = len(skills)
    targets: list[dict] = []
    for tid, label, tmpl in SKILL_TARGET_SPECS:
        if tmpl is not None:
            dest = Path(tmpl).expanduser().resolve()
            available = True
        elif project_root is not None and Path(project_root).is_dir():
            sub_rel = ".claude/skills" if tid == "project_claude" else ".agents/skills"
            dest = Path(project_root).resolve() / sub_rel
            available = True
        else:
            dest = None
            available = False

        installed_count = 0
        if available and dest is not None and dest.is_dir():
            installed_count = sum(1 for s in skills if (dest / s["folder"] / "SKILL.md").is_file())

        targets.append(
            {
                "id": tid,
                "label": label,
                "dest_dir": str(dest) if dest is not None else "",
                "available": available,
                "installed_count": installed_count,
                "total_count": total,
            }
        )

    return {
        "skills_dir": str(resolve_skills_dir(skills_dir)),
        "skills": [{"name": s["name"], "description": s["description"], "has_assets": s["has_assets"]} for s in skills],
        "targets": targets,
    }


def install_skills_to_target(
    target_id: str,
    skill_names: list[str] | None = None,
    skills_dir: Path | None = None,
    project_root: Path | None = None,
    custom_dir: Path | None = None,
) -> dict:
    """Copy bundled skills (with assets/) to the chosen AI client skills directory."""
    skills = discover_skills(skills_dir)
    if not skills:
        raise ValueError("当前安装包未包含内置 skills/ 目录")

    wanted = {str(x).strip() for x in (skill_names or []) if str(x).strip()}
    selected = [s for s in skills if not wanted or s["name"] in wanted or s["folder"] in wanted]
    if not selected:
        raise ValueError("未匹配到指定的内置 Skill")

    label, dest_root = resolve_install_target(target_id, project_root=project_root, custom_dir=custom_dir)
    dest_root.mkdir(parents=True, exist_ok=True)
    installed: list[str] = []
    for s in selected:
        src_dir = Path(s["dir"])
        dst_dir = dest_root / s["folder"]
        shutil.copytree(src_dir, dst_dir, dirs_exist_ok=True)
        installed.append(s["name"])

    return {
        "target_id": target_id,
        "target_label": label,
        "dest_dir": str(dest_root),
        "installed": installed,
        "count": len(installed),
    }
