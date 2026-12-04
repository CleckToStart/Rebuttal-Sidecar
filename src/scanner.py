"""Manuscript discovery, .gitignore filtering, and Git/archive baseline listing."""

from __future__ import annotations

import copy
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path

from proc_utils import run_cmd

_GIT_CACHE_LOCK = threading.Lock()
_HISTORY_CACHE: dict[tuple, dict] = {}
_BASELINES_CACHE: dict[tuple, dict] = {}
_MAX_CACHE_ENTRIES = 64


def clear_git_caches() -> None:
    """Release cached Git log and baseline lookup trees during idle hibernation."""
    with _GIT_CACHE_LOCK:
        _HISTORY_CACHE.clear()
        _BASELINES_CACHE.clear()


def git_repo_stamp(git_root: Path) -> tuple:
    """Compute a fast, subprocess-free repository state stamp (<0.05 ms)."""
    git_entry = git_root / ".git"
    if not git_entry.exists():
        return ()
    git_dir = git_entry
    if git_entry.is_file():
        try:
            first_line = git_entry.read_text(encoding="utf-8", errors="ignore").strip()
            if first_line.lower().startswith("gitdir:"):
                cand = Path(first_line[7:].strip())
                git_dir = cand if cand.is_absolute() else (git_root / cand).resolve()
        except OSError:
            return ()

    head_text = ""
    ref_target = ""
    head_file = git_dir / "HEAD"
    try:
        head_text = head_file.read_text(encoding="utf-8", errors="ignore").strip()
        if head_text.startswith("ref: "):
            ref_file = git_dir / head_text[5:].strip()
            if ref_file.is_file():
                ref_target = ref_file.read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        pass

    def _stat_sig(p: Path) -> tuple[int, int]:
        try:
            st = p.stat()
            return st.st_mtime_ns, st.st_size
        except OSError:
            return 0, 0

    return (
        head_text,
        ref_target,
        _stat_sig(git_dir / "packed-refs"),
        _stat_sig(git_dir / "refs" / "tags"),
        _stat_sig(git_dir / "refs" / "heads"),
    )

DOCUMENTCLASS_RE = re.compile(r"\\documentclass\b")
TRANSLATION_STEM_RE = re.compile(r"(?:^|[_\-])(zh|cn|translated|translation)(?:$|[_\-])")

COMPANION_ROLES = (
    (("title_page", "titlepage", "title"), "Title Page"),
    (("highlight",), "Highlights"),
    (("cover_letter", "coverletter", "cover"), "Cover Letter"),
    (("response", "rebuttal", "reply"), "Response Letter"),
    (("declaration", "conflict", "competing"), "Declaration"),
    (("credit", "author"), "Author Statement"),
    (("supplement", "appendix", "si"), "Supplement"),
)
COMPANION_TEXT_KEYWORDS = ("title", "highlight", "cover", "response", "rebuttal", "declaration", "credit", "author", "abstract")
GENERIC_DIR_TOKENS = {"main", "paper", "doc", "docs", "manuscript", "manuscripts", "tex"}
IGNORED_MANUSCRIPT_DIRS = {"latex_templates", "templates"}
MANUSCRIPT_CONTAINER_CANDIDATES = (
    "docs/manuscripts",
    "docs/manuscript",
    "manuscripts",
    "manuscript",
    "docs/papers",
    "docs/paper",
    "papers",
    "paper",
)
MANUSCRIPT_CONTAINER_NAMES = {"manuscripts", "manuscript", "papers", "paper"}
FALLBACK_SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    "dist",
    "build",
    "src",
    "tests",
    "test",
    "scripts",
    "installer",
    "skills",
    "web",
    "assets",
    "latex_templates",
    "templates",
    "figure_edit",
    "datas",
    "_archive",
}
RESEARCH_CORE_DOCS = (
    ("master_design", "主文档 (master_design.md)", "master_design.md"),
    ("claims_ledger", "证据台账 (claims_ledger.md)", "claims_ledger.md"),
    ("todo", "待办与排期 (todo.md)", "todo.md"),
)

RESEARCH_DOC_TEMPLATES: dict[str, str] = {
    "master_design": (
        "# 课题主文档（master_design.md）\n\n"
        "> **语言规范**：面向研究者阅读的所有课题设计文档**统一使用简体中文撰写**。请将本文件维护为唯一上层设计指南，严禁创建 `*_old.md` 或 `*_v2.md` 副本，演进由 Git 托管。\n\n"
        "## 1. 为什么做（Why — 研究动机与核心痛点）\n\n"
        "- **问题定义**：现有工作在何种真实约束下面临限制？\n"
        "- **结构性瓶颈**：现有基线失效的深层原因是什么？\n"
        "- **目标投稿期刊/会议**：拟投期刊或会议与核心定位。\n\n"
        "## 2. 怎么做（How — 核心洞察与方法设计）\n\n"
        "- **核心洞察（Key Insight）**：……\n"
        "- **核心模块拆解**：……\n"
        "- **实现与评测边界**：数据集划分（校准集 / 确认集隔离）、强基线与预算约束。\n\n"
        "## 3. 预期成果与主线假设（Expected Outcomes）\n\n"
        "| 假设 ID | 量化 / 定性核心目标 | 计划验证实验与统计检验 | 对应证据台账主线 |\n"
        "|---|---|---|---|\n"
        "| H1 | 主指标超越强基线 | 主基准对比 + 显著性检验 | C1 / C2 |\n"
        "| H2 | 各核心模块因果有效且可泛化 | 消融实验 + 确认集验证 | C2 / C3 |\n"
    ),
    "claims_ledger": (
        "# 证据台账（v1 主线版）\n\n"
        "<YYYY-MM-DD> 更新。按 [课题主文档](master_design.md) 编排，正文与附录出现的每一个数字必须来自本页，并能追溯到 `datas/README.md` 与实验记录。\n\n"
        "## 台账规则\n\n"
        "1. **强度分级**：`A`＝全量核心基准/完整划分独立可复算、统计检验完备；`B`＝单子集机制消融或试点样本；`C`＝早期辅助背景记录；`已证`＝形式化证明完备。\n"
        "2. **零泄露与协议隔离**：校准/开发集与确认/测试集严格隔离，补充协议与原始锁定结果分节标注，绝不回调阈值。\n"
        "3. **核心术语与指标口径**：在此统一定义关键指标符号与统计检验方法。\n\n"
        "---\n\n"
        "## 实验底座与任务范围依据\n\n"
        "| ID | 结论 | 精确数字 | 数据与记录出处 | 强度 |\n"
        "|---|---|---|---|---|\n"
        "| E1 | 评估底座与基础样本全量打通 | **N/N（100%）** 有效样本 | `datas/README.md`、实验记录 `exp-01` | A |\n\n"
        "---\n\n"
        "## 第一段故事：动机实证与问题诊断（C1）\n\n"
        "| ID | 结论 | 精确数字 | 数据与记录出处 | 强度 |\n"
        "|---|---|---|---|---|\n"
        "| E2 | 揭示基线核心失效模式与成本集中度 | **X%（a/b）** | 实验记录 `exp-02` | A |\n\n"
        "---\n\n"
        "## 第二段故事：核心方法机制、主实验与消融（C2）\n\n"
        "| ID | 结论 | 精确数字 | 数据与记录出处 | 强度 |\n"
        "|---|---|---|---|---|\n"
        "| E3 | 本文方法主基准表现显著优于对比基线 | 提升 **+Δ%（$p < 0.01$）** | 实验记录 `exp-03`、`main_results.csv` | A |\n"
        "| E4 | 关键模块消融验证因果贡献 | 退化 **−Δ%** | 消融记录 `ablation-01` | B |\n\n"
        "---\n\n"
        "## 第三段故事：泛化、效率与形式化保证（C3）\n\n"
        "| ID | 结论 | 精确数字 | 数据与记录出处 | 强度 |\n"
        "|---|---|---|---|---|\n"
        "| E5 | 跨模型 / 跨分布确认集样本外核验达标 | 节省 **Y%** 开销，损失 <= 上界 | 确认集记录 `verify-01` | A |\n"
        "| T1 | 有限样本 / 误差上界形式化定理 | Proposition / Theorem 1 | 形式化证明文档 | 已证 |\n"
    ),
    "todo": (
        "# 待办事项与预算排期（v1 主线）\n\n"
        "<YYYY-MM-DD> 更新（说明当前实验阶段、已封板进度与算力/API 预算状态）。所有对研究者可见的排期文档统一使用**简体中文**撰写。\n\n"
        "---\n\n"
        "## 1. 已完成实验封板总表（P0 – P1）\n\n"
        "- [x] **P0｜基础验证底座与基线跑通** — **已完成（封板）**\n"
        "  - 核心产出与结论摘要，并标注对应台账条目（如：台账 **E1** 升 `A`）。\n\n"
        "---\n\n"
        "## 2. 当前推进中与待办事项（按优先级分级）\n\n"
        "### P2｜补充验证与边界消融\n"
        "- [ ] **P2.1 跨模型 / 确认集补充核验** — 预期开销 / 验收标准\n"
        "- [ ] **P2.2 超参数敏感性与附录方差表格补全**\n\n"
        "### P3｜论文图表、正文定稿与复现包（零实验消耗）\n"
        "- [ ] **P3.1 绘制核心矢量主图（PDF + SVG，色盲安全配色，脚本从 `datas/*.csv` 确定性直出）**\n"
        "- [ ] **P3.2 撰写投稿正文与完整证明/超参附录（数字 100% 绑定 `证据台账`）**\n"
        "- [ ] **P3.3 双轨内部预审、引用核验与匿名复现包**\n\n"
        "---\n\n"
        "## 3. 决策记录与待确认问题\n\n"
        "- [ ] **`<YYYY-MM-DD>`** 记录尚未解决的异常现象、设计取舍或审稿潜在质疑。\n"
    ),
}

_RESEARCH_DOC_META = {key: (label, filename) for key, label, filename in RESEARCH_CORE_DOCS}


def scan_research_docs(project_root: Path) -> list[dict]:
    """Detect the three core research documents under docs/ (research-docs-workflow)."""
    docs_dir = project_root / "docs"
    items: list[dict] = []
    for key, label, filename in RESEARCH_CORE_DOCS:
        candidate = docs_dir / filename
        items.append(
            {
                "key": key,
                "label": label,
                "filename": filename,
                "rel_path": f"docs/{filename}",
                "path": str(candidate),
                "exists": candidate.is_file(),
            }
        )
    return items


def read_research_doc(project_root: Path, doc_key: str) -> dict:
    """Read one of the three core research docs under docs/ (or return starter template metadata)."""
    clean_key = str(doc_key or "").strip()
    if clean_key not in _RESEARCH_DOC_META:
        raise ValueError(f"Unsupported research doc key: {doc_key} (expected master_design, claims_ledger, or todo)")
    label, filename = _RESEARCH_DOC_META[clean_key]
    target = project_root / "docs" / filename
    exists = target.is_file()
    content = target.read_text(encoding="utf-8", errors="replace") if exists else ""
    return {
        "key": clean_key,
        "label": label,
        "filename": filename,
        "rel_path": f"docs/{filename}",
        "path": str(target),
        "exists": exists,
        "content": content,
        "template": RESEARCH_DOC_TEMPLATES[clean_key],
    }


def save_research_doc(
    project_root: Path,
    doc_key: str,
    content: str | None = None,
    init_template: bool = False,
) -> dict:
    """Atomically write or template-initialize one of the three core research docs under docs/."""
    clean_key = str(doc_key or "").strip()
    if clean_key not in _RESEARCH_DOC_META:
        raise ValueError(f"Unsupported research doc key: {doc_key} (expected master_design, claims_ledger, or todo)")
    _, filename = _RESEARCH_DOC_META[clean_key]
    target = project_root / "docs" / filename
    target.parent.mkdir(parents=True, exist_ok=True)
    if init_template and content is None:
        text = target.read_text(encoding="utf-8", errors="replace") if target.is_file() else RESEARCH_DOC_TEMPLATES[clean_key]
    elif content is None:
        text = RESEARCH_DOC_TEMPLATES[clean_key]
    else:
        text = str(content)
    tmp_path = target.with_suffix(".md.tmp")
    tmp_path.write_text(text, encoding="utf-8")
    os.replace(tmp_path, target)
    return read_research_doc(project_root, clean_key)


def classify_companion_role(filename: str) -> str:
    stem = Path(filename).stem.lower()
    if TRANSLATION_STEM_RE.search(stem):
        return "Translation"
    for keys, label in COMPANION_ROLES:
        if any(k in stem for k in keys):
            return label
    return "Companion"


def scan_companion_files(manuscript_dir: Path, entry_tex_name: str) -> list[dict]:
    """Discover non-main companion files (title page, highlights, cover letter, etc.)."""
    if not manuscript_dir.is_dir():
        return []

    companions: list[dict] = []
    for item in sorted(manuscript_dir.iterdir(), key=lambda p: p.name.lower()):
        if not item.is_file() or item.name.startswith(".") or item.name == entry_tex_name:
            continue
        suffix = item.suffix.lower()
        if suffix == ".tex":
            try:
                text = item.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if any(DOCUMENTCLASS_RE.search(_strip_tex_comment(line)) for line in text.splitlines()):
                companions.append(
                    {
                        "name": item.name,
                        "role": classify_companion_role(item.name),
                        "compilable": True,
                        "kind": "tex",
                    }
                )
        elif suffix in (".md", ".txt"):
            stem = item.stem.lower()
            if any(k in stem for k in COMPANION_TEXT_KEYWORDS):
                companions.append(
                    {
                        "name": item.name,
                        "role": classify_companion_role(item.name),
                        "compilable": False,
                        "kind": "text",
                    }
                )
    return companions


@dataclass(frozen=True)
class WorkspacePaths:
    project_root: Path
    manuscripts_dir: Path
    git_root: Path | None
    single_manuscript: Path | None = None
    layout_mode: str = "standard"


def _iter_active_subdirs(parent: Path, git_root: Path | None = None) -> list[Path]:
    if not parent.is_dir():
        return []
    out: list[Path] = []
    for sub in sorted(parent.iterdir(), key=lambda p: p.name.lower()):
        if not sub.is_dir() or sub.name.startswith((".", "_")):
            continue
        if sub.name.lower() in IGNORED_MANUSCRIPT_DIRS or sub.name.lower() in FALLBACK_SKIP_DIRS:
            continue
        if is_git_ignored(sub, git_root):
            continue
        out.append(sub)
    return out


def _container_status(container: Path, git_root: Path | None = None) -> tuple[bool, bool]:
    """Return (has_subfolder_manuscripts, has_direct_entry_tex)."""
    has_sub = any(find_entry_tex(sub) is not None for sub in _iter_active_subdirs(container, git_root))
    has_direct = find_entry_tex(container) is not None
    return has_sub, has_direct


def _strip_tex_comment(line: str) -> str:
    """Return line portion before the first unescaped '%' character."""
    for idx, ch in enumerate(line):
        if ch == "%" and (idx == 0 or line[idx - 1] != "\\"):
            return line[:idx]
    return line


def find_entry_tex(manuscript_dir: Path, preferred_name: str = "") -> Path | None:
    """Locate the main .tex entry file containing \\documentclass."""
    if not manuscript_dir.is_dir():
        return None

    pref = preferred_name.lower()
    candidates = sorted(
        manuscript_dir.glob("*.tex"),
        key=lambda p: (
            bool(pref) and p.name.lower() != pref,
            p.name.lower() != "main.tex",
            classify_companion_role(p.name) != "Companion",
            p.name.lower(),
        ),
    )
    for tex_file in candidates:
        try:
            text = tex_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            if DOCUMENTCLASS_RE.search(_strip_tex_comment(line)):
                return tex_file
    return None


def _find_git_root(start_dir: Path) -> Path | None:
    try:
        res = run_cmd(["git", "rev-parse", "--show-toplevel"], cwd=start_dir, timeout=10)
    except OSError:
        return None
    if res.returncode == 0 and res.stdout.strip():
        return Path(res.stdout.strip()).resolve()
    return None


def resolve_workspace(path_str: str) -> WorkspacePaths:
    """Resolve project_root, manuscripts_dir, and optional git_root from a user path flexibly."""
    target = Path(path_str).expanduser().resolve()
    if not target.is_dir():
        raise FileNotFoundError(f"Workspace directory not found: {target}")

    git_root = _find_git_root(target)
    single_manuscript: Path | None = None
    layout_mode = "standard"

    if find_entry_tex(target) is not None:
        if target.parent.name.lower() in MANUSCRIPT_CONTAINER_NAMES and target.parent.parent.name.lower() == "docs":
            project_root = target.parent.parent.parent
            manuscripts_dir = target.parent
        else:
            project_root = target
            manuscripts_dir = target.parent
        single_manuscript = target
        layout_mode = "single"
    else:
        existing_containers = [
            target / Path(rel)
            for rel in MANUSCRIPT_CONTAINER_CANDIDATES
            if (target / Path(rel)).is_dir()
        ]
        chosen_container: Path | None = None
        chosen_is_direct_single = False
        for cand in existing_containers:
            has_sub, has_direct = _container_status(cand, git_root)
            if has_sub or has_direct:
                chosen_container = cand
                chosen_is_direct_single = (not has_sub) and has_direct
                break
        if chosen_container is None and existing_containers:
            chosen_container = existing_containers[0]

        if chosen_container is not None:
            project_root = target
            if chosen_is_direct_single:
                single_manuscript = chosen_container
                manuscripts_dir = chosen_container.parent
                layout_mode = "single"
            else:
                manuscripts_dir = chosen_container
                layout_mode = "standard"
        elif target.name.lower() in MANUSCRIPT_CONTAINER_NAMES:
            project_root = target.parent.parent if target.parent.name.lower() == "docs" else target.parent
            manuscripts_dir = target
            layout_mode = "standard"
        else:
            project_root = target
            direct_subs = _iter_active_subdirs(target, git_root)
            if any(find_entry_tex(sub) is not None for sub in direct_subs):
                manuscripts_dir = target
                layout_mode = "fallback"
            else:
                found_parent: Path | None = None
                for sub in direct_subs:
                    for grand in _iter_active_subdirs(sub, git_root):
                        if find_entry_tex(grand) is not None:
                            found_parent = sub
                            break
                    if found_parent is not None:
                        break
                manuscripts_dir = found_parent if found_parent is not None else target
                layout_mode = "fallback" if found_parent is not None else "standard"

    if git_root is None and project_root != target:
        git_root = _find_git_root(project_root)

    return WorkspacePaths(
        project_root=project_root,
        manuscripts_dir=manuscripts_dir,
        git_root=git_root,
        single_manuscript=single_manuscript,
        layout_mode=layout_mode,
    )


def is_git_ignored(path: Path, git_root: Path | None) -> bool:
    """Return True if path is ignored by the repository's .gitignore rules."""
    if not git_root:
        return False
    try:
        res = run_cmd(["git", "check-ignore", "-q", str(path)], cwd=git_root, timeout=10)
    except OSError:
        return False
    return res.returncode == 0


def list_archive_baselines(manuscripts_dir: Path) -> list[dict]:
    """Scan _archive/ subdirectories for valid manuscript snapshots."""
    archive_dir = manuscripts_dir / "_archive"
    if not archive_dir.is_dir():
        return []

    archives = []
    for sub in sorted(archive_dir.iterdir(), key=lambda p: p.name.lower()):
        if not sub.is_dir() or sub.name.startswith("."):
            continue
        entry = find_entry_tex(sub)
        if entry:
            archives.append(
                {
                    "type": "archive",
                    "ref": sub.name,
                    "label": f"Archive: {sub.name}",
                    "entry_tex": entry.name,
                }
            )
    return archives


def scan_workspace(path_str: str) -> dict:
    """Scan manuscripts_dir for active manuscripts, _archive baselines, and research docs."""
    ws = resolve_workspace(path_str)
    manuscripts = []
    if ws.single_manuscript is not None:
        entry = find_entry_tex(ws.single_manuscript)
        if entry:
            manuscripts.append(
                {
                    "name": ws.single_manuscript.name,
                    "path": str(ws.single_manuscript),
                    "entry_tex": entry.name,
                    "has_todo": (ws.single_manuscript / ".rebuttal_todo.json").is_file(),
                    "has_figure_edit": (ws.single_manuscript / "figure_edit").is_dir(),
                    "has_datas_dir": (ws.single_manuscript / "datas").is_dir(),
                    "has_datas_readme": (ws.single_manuscript / "datas" / "README.md").is_file(),
                    "companions": scan_companion_files(ws.single_manuscript, entry.name),
                }
            )
    else:
        for sub in sorted(ws.manuscripts_dir.iterdir(), key=lambda p: p.name.lower()):
            if not sub.is_dir() or sub.name.startswith((".", "_")):
                continue
            if sub.name.lower() in IGNORED_MANUSCRIPT_DIRS:
                continue
            if is_git_ignored(sub, ws.git_root):
                continue
            entry = find_entry_tex(sub)
            if not entry:
                continue
            manuscripts.append(
                {
                    "name": sub.name,
                    "path": str(sub),
                    "entry_tex": entry.name,
                    "has_todo": (sub / ".rebuttal_todo.json").is_file(),
                    "has_figure_edit": (sub / "figure_edit").is_dir(),
                    "has_datas_dir": (sub / "datas").is_dir(),
                    "has_datas_readme": (sub / "datas" / "README.md").is_file(),
                    "companions": scan_companion_files(sub, entry.name),
                }
            )

    detected_container = ""
    try:
        rel_c = ws.manuscripts_dir.resolve().relative_to(ws.project_root.resolve()).as_posix()
        detected_container = "" if rel_c == "." else rel_c
    except ValueError:
        detected_container = ws.manuscripts_dir.name

    return {
        "project_root": str(ws.project_root),
        "manuscripts_dir": str(ws.manuscripts_dir),
        "detected_container": detected_container,
        "layout_mode": ws.layout_mode,
        "git_root": str(ws.git_root) if ws.git_root else "",
        "manuscripts": manuscripts,
        "archive_baselines": list_archive_baselines(ws.manuscripts_dir),
        "research_docs": scan_research_docs(ws.project_root),
    }


def _posix_rel_dir(path: Path, git_root: Path) -> str:
    resolved = path.resolve()
    root_resolved = git_root.resolve()
    if resolved == root_resolved:
        return ""
    return resolved.relative_to(root_resolved).as_posix()


def _posix_parent(posix_path: str) -> str:
    return posix_path.rsplit("/", 1)[0] if "/" in posix_path else ""


def _parse_commit_lines(stdout: str, kind: str = "commit") -> list[dict]:
    items: list[dict] = []
    for line in stdout.splitlines():
        parts = line.split("\x00", 3)
        if len(parts) != 4:
            continue
        short_hash, full_hash, date_str, subject = parts
        items.append(
            {
                "type": "git",
                "ref": short_hash,
                "commit": full_hash,
                "date": date_str,
                "kind": kind,
                "label": f"{short_hash} ({date_str}) {subject}",
            }
        )
    return items


def discover_manuscript_history_paths(git_root: Path, manuscript_dir: Path, entry_name: str = "") -> dict:
    """Discover current and pre-relocation Git paths for a manuscript across moves and file splits."""
    cache_key = (str(git_root.resolve()), git_repo_stamp(git_root), str(manuscript_dir.resolve()), entry_name)
    with _GIT_CACHE_LOCK:
        cached = _HISTORY_CACHE.get(cache_key)
    if cached is not None:
        return copy.deepcopy(cached)

    rel_dir = _posix_rel_dir(manuscript_dir, git_root)
    entry_tex = find_entry_tex(manuscript_dir, preferred_name=entry_name)
    ename = entry_name or (entry_tex.name if entry_tex else "main.tex")

    dirs: list[str] = []
    root_files: list[str] = []

    def add_dir(d: str, root_file: str = "") -> None:
        if d not in dirs:
            dirs.append(d)
        if d == "" and root_file and root_file not in root_files:
            root_files.append(root_file)

    add_dir(rel_dir, ename if rel_dir == "" else "")
    rel_entry = f"{rel_dir}/{ename}" if rel_dir else ename

    try:
        follow_res = run_cmd(
            ["git", "log", "--follow", "-M15%", "-n", "80", "--name-only", "--pretty=format:", "--", rel_entry],
            cwd=git_root,
            timeout=10,
        )
        if follow_res.returncode == 0:
            for raw in follow_res.stdout.splitlines():
                p = raw.strip()
                if p:
                    parent = _posix_parent(p)
                    add_dir(parent, p if parent == "" else "")

        inspected: set[str] = set()
        for _ in range(3):
            pending = [d for d in dirs if d and d not in inspected]
            if not pending:
                break
            for d in pending:
                inspected.add(d)
                oldest_res = run_cmd(
                    ["git", "log", "--reverse", "-n", "200", "--pretty=format:%H", "--", d],
                    cwd=git_root,
                    timeout=10,
                )
                oldest_lines = [l.strip() for l in oldest_res.stdout.splitlines() if l.strip()] if oldest_res.returncode == 0 else []
                if not oldest_lines:
                    continue
                oldest_commit = oldest_lines[0]
                show_res = run_cmd(
                    ["git", "show", "-M15%", "-C15%", "--name-status", "--pretty=format:", oldest_commit],
                    cwd=git_root,
                    timeout=10,
                )
                matched_move = False
                deleted_main_tex: list[str] = []
                if show_res.returncode == 0:
                    for raw in show_res.stdout.splitlines():
                        cols = raw.split("\t")
                        if len(cols) >= 3 and cols[0].startswith(("R", "C")):
                            old_p, new_p = cols[1], cols[2]
                            if new_p == d or new_p.startswith(f"{d}/"):
                                rel_inside = new_p[len(d) + 1 :] if new_p.startswith(f"{d}/") else ""
                                if "/" in rel_inside and old_p.endswith(f"/{rel_inside}"):
                                    old_dir = old_p[: -len(rel_inside) - 1]
                                elif "/" in rel_inside and old_p == rel_inside:
                                    old_dir = ""
                                else:
                                    old_dir = _posix_parent(old_p)
                                if old_dir != d:
                                    matched_move = True
                                add_dir(old_dir, old_p if old_dir == "" else "")
                        elif len(cols) >= 2 and cols[0] == "D":
                            old_p = cols[1]
                            if old_p.lower().endswith(".tex") and classify_companion_role(Path(old_p).name) == "Companion":
                                deleted_main_tex.append(old_p)

                if not matched_move and deleted_main_tex:
                    tokens = {
                        t
                        for t in re.split(r"[^a-z0-9]+", manuscript_dir.name.lower())
                        if len(t) >= 3 and t not in GENERIC_DIR_TOKENS
                    }
                    by_parent: dict[str, list[str]] = {}
                    for p in deleted_main_tex:
                        by_parent.setdefault(_posix_parent(p), []).append(p)
                    selected_parents = [
                        parent
                        for parent in by_parent
                        if any(tok in parent.lower() or any(tok in Path(p).stem.lower() for p in by_parent[parent]) for tok in tokens)
                    ]
                    if not selected_parents and len(by_parent) == 1:
                        selected_parents = list(by_parent.keys())
                    for parent in selected_parents:
                        add_dir(parent, by_parent[parent][0] if parent == "" else "")
                        matched_move = True

                if not matched_move:
                    parent_tree = run_cmd(
                        ["git", "ls-tree", "-r", "--name-only", f"{oldest_commit}^"],
                        cwd=git_root,
                        timeout=10,
                    )
                    if parent_tree.returncode == 0:
                        target_folder = manuscript_dir.name.lower()
                        for raw in parent_tree.stdout.splitlines():
                            p = raw.strip()
                            if p.lower().endswith(".tex"):
                                parent = _posix_parent(p)
                                if Path(parent).name.lower() == target_folder:
                                    add_dir(parent, p if parent == "" else "")
    except OSError:
        pass

    result = {"dirs": dirs, "root_files": root_files}
    with _GIT_CACHE_LOCK:
        if len(_HISTORY_CACHE) >= _MAX_CACHE_ENTRIES:
            _HISTORY_CACHE.clear()
        _HISTORY_CACHE[cache_key] = copy.deepcopy(result)
    return result


def resolve_manuscript_tree_at_ref(
    git_root: Path,
    ref: str,
    manuscript_dir: Path,
    entry_name: str = "",
    history: dict | None = None,
) -> str | None:
    """Locate the POSIX subdirectory (or '' for repo root) containing the manuscript at ref."""
    if not ref or ref.startswith("-"):
        return None
    entry_tex = find_entry_tex(manuscript_dir, preferred_name=entry_name)
    ename = entry_name or (entry_tex.name if entry_tex else "main.tex")
    hist = history or discover_manuscript_history_paths(git_root, manuscript_dir, ename)

    try:
        for cand_dir in hist["dirs"]:
            tree_spec = f"{ref}:{cand_dir}" if cand_dir else ref
            res = run_cmd(["git", "ls-tree", "--name-only", tree_spec], cwd=git_root, timeout=10)
            if res.returncode != 0:
                continue
            names = {line.strip() for line in res.stdout.splitlines() if line.strip()}
            if cand_dir:
                if ename in names or any(n.lower().endswith(".tex") for n in names):
                    return cand_dir
            else:
                if ename in names or bool(names & set(hist["root_files"])) or any(
                    n.lower().endswith(".tex") and classify_companion_role(n) == "Companion" for n in names
                ):
                    return ""

        full_res = run_cmd(["git", "ls-tree", "-r", "--name-only", ref], cwd=git_root, timeout=10)
        if full_res.returncode != 0:
            return None
        tex_paths = [
            p.strip()
            for p in full_res.stdout.splitlines()
            if p.strip().lower().endswith(".tex") and classify_companion_role(Path(p.strip()).name) == "Companion"
        ]
        if not tex_paths:
            return None
        folder_lower = manuscript_dir.name.lower()
        exact_folder = [p for p in tex_paths if Path(_posix_parent(p)).name.lower() == folder_lower]
        for pool in (exact_folder, tex_paths):
            with_ename = [p for p in pool if Path(p).name.lower() == ename.lower()]
            if len(with_ename) == 1:
                return _posix_parent(with_ename[0])
            if pool is exact_folder and pool:
                return _posix_parent(sorted(pool, key=lambda x: (Path(x).name.lower() != "main.tex", len(x)))[0])
        if len(tex_paths) == 1:
            return _posix_parent(tex_paths[0])
    except OSError:
        return None
    return None


def verify_git_baseline_ref(ws: WorkspacePaths, manuscript_name: str, ref: str) -> dict:
    """Validate an arbitrary Git ref (hash/branch/tag) and verify manuscript presence in that commit."""
    clean_ref = ref.strip()
    if not ws.git_root:
        raise ValueError("当前工作区未绑定 Git 仓库")
    if not clean_ref or clean_ref.startswith("-"):
        raise ValueError("请输入有效的 Git 提交哈希、分支或 Tag")

    show_res = run_cmd(
        ["git", "show", "-s", "--date=short", "--pretty=format:%h%x00%H%x00%ad%x00%s", f"{clean_ref}^{{commit}}"],
        cwd=ws.git_root,
        timeout=10,
    )
    if show_res.returncode != 0 or not show_res.stdout.strip():
        raise ValueError(f"未找到 Git 引用: {clean_ref}")

    parsed = _parse_commit_lines(show_res.stdout, kind="custom")
    if not parsed:
        raise ValueError(f"无法解析 Git 引用: {clean_ref}")
    item = parsed[0]
    manuscript_dir = (ws.manuscripts_dir / manuscript_name).resolve()
    entry_tex = find_entry_tex(manuscript_dir)
    ename = entry_tex.name if entry_tex else "main.tex"
    tree = resolve_manuscript_tree_at_ref(ws.git_root, item["commit"], manuscript_dir, ename)
    if tree is None:
        raise ValueError(f"提交 '{clean_ref}' 中未找到稿件 {manuscript_name} 的 LaTeX 源文件")

    item["ref"] = clean_ref if len(clean_ref) <= 24 else item["ref"]
    item["label"] = f"{item['ref']} ({item['date']}) {item['label'].split(' ', 2)[2]}"
    return item


def list_baselines(ws: WorkspacePaths, manuscript_name: str, include_all_commits: bool = False) -> dict:
    """Return _archive and Git baselines across directory relocations, optionally including repo-wide commits."""
    archive_dir = ws.manuscripts_dir / "_archive"
    try:
        arc_mtime = archive_dir.stat().st_mtime_ns if archive_dir.is_dir() else 0
    except OSError:
        arc_mtime = 0
    stamp = git_repo_stamp(ws.git_root) if ws.git_root else ()
    b_key = (
        str(ws.manuscripts_dir.resolve()),
        manuscript_name,
        bool(include_all_commits),
        arc_mtime,
        stamp,
    )
    with _GIT_CACHE_LOCK:
        cached = _BASELINES_CACHE.get(b_key)
    if cached is not None:
        return copy.deepcopy(cached)

    archives = list_archive_baselines(ws.manuscripts_dir)
    git_baselines: list[dict] = []
    meta = {"tracked_paths": [], "relocated": False, "all_commits": include_all_commits}

    if not ws.git_root:
        res_no_git = {"archive": archives, "git": git_baselines, "meta": meta}
        with _GIT_CACHE_LOCK:
            if len(_BASELINES_CACHE) >= _MAX_CACHE_ENTRIES:
                _BASELINES_CACHE.clear()
            _BASELINES_CACHE[b_key] = copy.deepcopy(res_no_git)
        return res_no_git

    manuscript_dir = (ws.manuscripts_dir / manuscript_name).resolve()
    try:
        manuscript_dir.relative_to(ws.git_root)
    except ValueError:
        return {"archive": archives, "git": git_baselines, "meta": meta}

    entry_tex = find_entry_tex(manuscript_dir)
    ename = entry_tex.name if entry_tex else "main.tex"
    hist = discover_manuscript_history_paths(ws.git_root, manuscript_dir, ename)
    meta["tracked_paths"] = [d or "." for d in hist["dirs"]]
    meta["relocated"] = len(hist["dirs"]) > 1

    pathspecs = [d for d in hist["dirs"] if d]
    if "" in hist["dirs"]:
        pathspecs.extend(hist["root_files"] or [":(top)*.tex", ":(top)*.bib"])

    try:
        tags_res = run_cmd(["git", "tag", "-l", "--sort=-creatordate"], cwd=ws.git_root, timeout=10)
        if tags_res.returncode == 0:
            for tag in tags_res.stdout.splitlines()[:20]:
                tag = tag.strip()
                if not tag or tag.startswith("-"):
                    continue
                if resolve_manuscript_tree_at_ref(ws.git_root, tag, manuscript_dir, ename, history=hist) is not None:
                    git_baselines.append({"type": "git", "ref": tag, "kind": "tag", "label": f"Tag: {tag}"})

        scoped_commits: list[dict] = []
        earliest_ms_commit = ""
        if pathspecs:
            log_res = run_cmd(
                ["git", "log", "-n", "50", "--date=short", "--pretty=format:%h%x00%H%x00%ad%x00%s", "--", *pathspecs],
                cwd=ws.git_root,
                timeout=10,
            )
            if log_res.returncode == 0:
                scoped_commits = _parse_commit_lines(log_res.stdout, kind="commit")

            earliest_res = run_cmd(
                ["git", "log", "--reverse", "--pretty=format:%H", "--", *pathspecs],
                cwd=ws.git_root,
                timeout=10,
            )
            if earliest_res.returncode == 0:
                earliest_lines = [l.strip() for l in earliest_res.stdout.splitlines() if l.strip()]
                if earliest_lines:
                    earliest_ms_commit = earliest_lines[0]

        if include_all_commits:
            scoped_hashes = {c["commit"] for c in scoped_commits}
            all_res = run_cmd(
                ["git", "log", "-n", "60", "--date=short", "--pretty=format:%h%x00%H%x00%ad%x00%s"],
                cwd=ws.git_root,
                timeout=10,
            )
            if all_res.returncode == 0:
                for item in _parse_commit_lines(all_res.stdout, kind="commit"):
                    if item["commit"] not in scoped_hashes:
                        item["label"] = f"[全库] {item['label']}"
                    git_baselines.append(item)
                    if earliest_ms_commit and item["commit"] == earliest_ms_commit:
                        break
        else:
            git_baselines.extend(scoped_commits)
    except OSError:
        pass

    result = {"archive": archives, "git": git_baselines, "meta": meta}
    with _GIT_CACHE_LOCK:
        if len(_BASELINES_CACHE) >= _MAX_CACHE_ENTRIES:
            _BASELINES_CACHE.clear()
        _BASELINES_CACHE[b_key] = copy.deepcopy(result)
    return result
