"""Visual Command Center analyzers: pre-flight checks, anti-appendix radar, claim matrix, and rebuttal lens."""

from __future__ import annotations

import re
from pathlib import Path

from diff_engine import extract_diff_hunks, flatten_tex
from scanner import (
    WorkspacePaths,
    classify_companion_role,
    find_entry_tex,
    scan_companion_files,
    scan_research_docs,
)
from todo_manager import compute_rebuttal_linkage

_COMMENT_RE = re.compile(r"(?<!\\)%.*$", re.MULTILINE)
_DOC_BEGIN_RE = re.compile(r"\\begin\{document\}")
_DOC_END_RE = re.compile(r"\\end\{document\}")
_APPENDIX_RE = re.compile(r"\\appendix\b|\\begin\{appendices\}")
_SEC_HEAD_RE = re.compile(r"\\section\*?\{((?:[^{}]|\{[^{}]*\})*)\}")
_CITE_RE = re.compile(r"\\cite[a-zA-Z*]*\s*(?:\[[^\]]*\]\s*)*\{([^}]+)\}")
_BIB_KEY_RE = re.compile(r"@\w+\s*\{\s*([^,\s]+)\s*,")
_AUTHOR_CMD_RE = re.compile(r"\\author(?:\[[^\]]*\])?\{((?:[^{}]|\{[^{}]*\})*)\}", re.DOTALL)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_GITHUB_RE = re.compile(r"https?://(?:www\.)?github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", re.IGNORECASE)
_TABLE_ENV_RE = re.compile(r"\\begin\{table\*?\}(.*?)\\end\{table\*?\}", re.DOTALL)

AI_BUZZWORDS = (
    "innovative",
    "groundbreaking",
    "paradigm-shifting",
    "transformative",
    "delve",
    "tapestry",
    "testament",
    "seamlessly",
    "unlock the full potential",
)

_PARAM_ASSIGN_RE = re.compile(
    r"\b(alpha|beta|gamma|lambda|tau|temperature|lr|learning_rate|weight|epochs?|batch_size|T)\s*=\s*([0-9]+(?:\.[0-9]+)?(?:e-?[0-9]+)?)",
    re.IGNORECASE,
)


def _strip_comments(tex: str) -> str:
    return _COMMENT_RE.sub("", tex)


def _word_count(text: str) -> int:
    clean = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?", " ", text)
    return len(re.findall(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]", clean))


def _scope_for_todo(item: dict) -> str:
    text = f"{item.get('target_location', '')} {item.get('summary', '')} {item.get('response_draft', '')}".lower()
    if "[appendix]" in text or "appendix" in text or "附录" in text:
        return "appendix"
    return "main"


def _collect_bib_keys(manuscript_dir: Path, manuscripts_dir: Path) -> tuple[set[str], int]:
    keys: set[str] = set()
    bib_files: list[Path] = []
    for folder in (manuscript_dir, manuscripts_dir):
        if folder.is_dir():
            bib_files.extend(sorted(folder.glob("*.bib")))
    seen_paths: set[Path] = set()
    count = 0
    for bf in bib_files:
        res = bf.resolve()
        if res in seen_paths or not res.is_file():
            continue
        seen_paths.add(res)
        count += 1
        text = res.read_text(encoding="utf-8", errors="replace")
        for m in _BIB_KEY_RE.finditer(text):
            keys.add(m.group(1).strip())
    return keys, count


def _check_highlights(manuscript_dir: Path, companions: list[dict]) -> dict:
    hl_comp = next((c for c in companions if c["role"] == "Highlights"), None)
    if hl_comp is None:
        return {
            "id": "highlights",
            "title": "Highlights 字数红线",
            "status": "warn",
            "summary": "未检测到 Highlights 文件",
            "details": ["投稿多数期刊需 3–5 条 ≤85 字符亮点；如当前投稿会议可忽略。"],
        }
    text = (manuscript_dir / hl_comp["name"]).read_text(encoding="utf-8", errors="replace")
    bullets: list[str] = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("\\item"):
            bullets.append(re.sub(r"^\\item\s*", "", s))
        elif s.startswith(("- ", "* ")) and len(s) > 2:
            bullets.append(s[2:].strip())
    over = [f"第 {idx + 1} 条 ({len(b)} 字符): {b[:40]}..." for idx, b in enumerate(bullets) if len(b) > 85]
    if not bullets:
        return {
            "id": "highlights",
            "title": "Highlights 字数红线",
            "status": "warn",
            "summary": f"{hl_comp['name']} 中未解析到要点条目",
            "details": [],
        }
    if over or not (3 <= len(bullets) <= 5):
        details = list(over)
        if not (3 <= len(bullets) <= 5):
            details.insert(0, f"当前条目数为 {len(bullets)} 条，建议控制在 3–5 条。")
        return {
            "id": "highlights",
            "title": "Highlights 字数红线",
            "status": "fail" if over else "warn",
            "summary": f"{len(over)} 条超 85 字符" if over else f"共 {len(bullets)} 条（建议 3–5 条）",
            "details": details,
        }
    return {
        "id": "highlights",
        "title": "Highlights 字数红线",
        "status": "pass",
        "summary": f"{len(bullets)} 条要点全部 ≤85 字符",
        "details": [],
    }


def _check_anonymity(stripped_tex: str) -> dict:
    issues: list[str] = []
    for am in _AUTHOR_CMD_RE.finditer(stripped_tex):
        val = re.sub(r"\\(and|thanks\{[^}]*\})", " ", am.group(1)).strip()
        low = val.lower()
        if val and "anonymous" not in low and "blind" not in low:
            issues.append(f"疑似非匿名 \\author{{}}: {val[:60]}")
            break
    emails = [m.group(0) for m in _EMAIL_RE.finditer(stripped_tex) if "example.com" not in m.group(0).lower()]
    if emails:
        issues.append(f"正文检测到邮箱 ({emails[0]})，双盲投稿建议移至 title_page.tex")
    repos = [m.group(1) for m in _GITHUB_RE.finditer(stripped_tex) if "anonymous" not in m.group(1).lower()]
    if repos:
        issues.append(f"正文包含具名 GitHub 链接 (github.com/{repos[0]})")
    if re.search(r"\\section\*?\{[^}]*acknowledg", stripped_tex, re.IGNORECASE):
        issues.append("正文包含 Acknowledgments 小节，双盲审稿阶段建议移至 title_page.tex")

    if issues:
        return {
            "id": "anonymity",
            "title": "双盲匿名合规",
            "status": "warn",
            "summary": f"发现 {len(issues)} 处潜在署名/链接暴露",
            "details": issues,
        }
    return {
        "id": "anonymity",
        "title": "双盲匿名合规",
        "status": "pass",
        "summary": "未发现署名、邮箱或具名代码库暴露",
        "details": [],
    }


def _check_citations(stripped_tex: str, manuscript_dir: Path, manuscripts_dir: Path) -> dict:
    cited_keys: list[str] = []
    for cm in _CITE_RE.finditer(stripped_tex):
        for raw_k in cm.group(1).split(","):
            k = raw_k.strip()
            if k and k not in cited_keys:
                cited_keys.append(k)
    bib_keys, bib_count = _collect_bib_keys(manuscript_dir, manuscripts_dir)
    if not cited_keys and bib_count == 0:
        return {
            "id": "citations",
            "title": "引用完整性核验",
            "status": "pass",
            "summary": "正文无外部 \\cite{} 引用（或使用内嵌文献）",
            "details": [],
        }
    missing = [k for k in cited_keys if k not in bib_keys] if bib_count > 0 else []
    if bib_count == 0 and cited_keys:
        return {
            "id": "citations",
            "title": "引用完整性核验",
            "status": "warn",
            "summary": f"引用了 {len(cited_keys)} 个条目但未发现 .bib 文件",
            "details": [f"前 5 个引用键: {', '.join(cited_keys[:5])}"],
        }
    if missing:
        return {
            "id": "citations",
            "title": "引用完整性核验",
            "status": "fail",
            "summary": f"{len(missing)}/{len(cited_keys)} 个 \\cite 键在 .bib 中缺失",
            "details": [f"缺失键: {', '.join(missing[:8])}"],
        }
    return {
        "id": "citations",
        "title": "引用完整性核验",
        "status": "pass",
        "summary": f"{len(cited_keys)} 个正文 \\cite 键全部在 .bib 中匹配",
        "details": [],
    }


def _build_appendix_radar(
    stripped_tex: str,
    diff_hunks: list[dict],
    todo_items: list[dict],
) -> dict:
    b_m = _DOC_BEGIN_RE.search(stripped_tex)
    e_m = _DOC_END_RE.search(stripped_tex, b_m.end() if b_m else 0)
    body = stripped_tex[(b_m.end() if b_m else 0) : (e_m.start() if e_m else len(stripped_tex))]

    app_m = _APPENDIX_RE.search(body)
    main_tex = body[: app_m.start()] if app_m else body
    app_tex = body[app_m.start() :] if app_m else ""

    hunk_by_sec: dict[str, int] = {}
    for h in diff_hunks:
        sec = str(h.get("section") or "Body")
        hunk_by_sec[sec] = hunk_by_sec.get(sec, 0) + 1

    def _split_sections(region: str, zone: str) -> list[dict]:
        matches = list(_SEC_HEAD_RE.finditer(region))
        if not matches:
            wc = _word_count(region)
            return [{"title": "Appendix" if zone == "appendix" else "Main Body", "zone": zone, "words": wc, "hunks": hunk_by_sec.get("Document", 0)}] if wc else []
        secs: list[dict] = []
        for idx, m in enumerate(matches):
            start = m.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(region)
            title = re.sub(r"\s+", " ", m.group(1)).strip() or f"Section {idx + 1}"
            secs.append(
                {
                    "title": title,
                    "zone": zone,
                    "words": _word_count(region[start:end]),
                    "hunks": hunk_by_sec.get(title, 0),
                }
            )
        return secs

    main_secs = _split_sections(main_tex, "main")
    app_secs = _split_sections(app_tex, "appendix") if app_tex else []
    main_words = sum(s["words"] for s in main_secs) or _word_count(main_tex)
    app_words = sum(s["words"] for s in app_secs) or _word_count(app_tex)
    total_words = max(1, main_words + app_words)

    opening_words = 0
    for s in main_secs:
        low = s["title"].lower()
        if any(tok in low for tok in ("intro", "relat", "method", "prelim", "approach", "framework", "problem")):
            opening_words += s["words"]
    if opening_words == 0 and main_secs:
        opening_words = sum(s["words"] for s in main_secs[: max(1, len(main_secs) // 2)])
    results_words = max(0, main_words - opening_words)

    def _scan_ai_tells(text: str, zone: str) -> list[dict]:
        low = text.lower()
        hits: list[dict] = []
        for term in AI_BUZZWORDS:
            cnt = len(re.findall(r"\b" + re.escape(term) + r"\b", low))
            if cnt > 0:
                hits.append({"term": term, "count": cnt, "zone": zone})
        dash_cnt = text.count("---") + text.count("\u2014")
        if dash_cnt >= 3:
            hits.append({"term": "em-dash (--- / —)", "count": dash_cnt, "zone": zone})
        return hits

    ai_tells = _scan_ai_tells(main_tex, "main") + _scan_ai_tells(app_tex, "appendix")

    def _extract_params(text: str) -> dict[str, set[str]]:
        out: dict[str, set[str]] = {}
        for pm in _PARAM_ASSIGN_RE.finditer(text):
            key = pm.group(1).lower()
            out.setdefault(key, set()).add(pm.group(2))
        return out

    main_params = _extract_params(main_tex)
    app_params = _extract_params(app_tex)
    param_warnings: list[str] = []
    for k, vals in app_params.items():
        if k in main_params and vals != main_params[k]:
            param_warnings.append(
                f"参数 `{k}` 在正文中为 {', '.join(sorted(main_params[k]))}，在附录中为 {', '.join(sorted(vals))}"
            )

    unpolished_tables = 0
    for tm in _TABLE_ENV_RE.finditer(app_tex):
        tbl = tm.group(1)
        if "\\pm" not in tbl and "std" not in tbl.lower() and "±" not in tbl and "exploratory" not in tbl.lower():
            unpolished_tables += 1
    if unpolished_tables:
        param_warnings.append(f"附录中有 {unpolished_tables} 个表格未见显著 ±/std 方差或 Exploratory 说明，易遭 AI 审稿质疑统计完备性。")

    main_todos = sum(1 for t in todo_items if _scope_for_todo(t) == "main")
    app_todos = sum(1 for t in todo_items if _scope_for_todo(t) == "appendix")

    return {
        "has_appendix": bool(app_tex.strip()),
        "main_words": main_words,
        "appendix_words": app_words,
        "opening_pct": round((opening_words / total_words) * 100),
        "results_pct": round((results_words / total_words) * 100),
        "appendix_pct": round((app_words / total_words) * 100),
        "sections": (main_secs + app_secs)[:18],
        "ai_tells": ai_tells,
        "param_warnings": param_warnings,
        "todo_scope": {"main": main_todos, "appendix": app_todos},
    }


def _build_claim_matrix(project_root: Path, manuscript_dir: Path, stripped_tex: str) -> list[dict]:
    ledger_path = project_root / "docs" / "claims_ledger.md"
    if not ledger_path.is_file():
        return []
    datas_readme = manuscript_dir / "datas" / "README.md"
    datas_text = datas_readme.read_text(encoding="utf-8", errors="replace").lower() if datas_readme.is_file() else ""
    tex_lower = stripped_tex.lower().replace("\\%", "%")
    docs_dir = project_root / "docs"

    rows: list[dict] = []
    current_section = ""
    table_mode = ""

    for raw in ledger_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if line.startswith("#"):
            heading = line.lstrip("#").strip()
            if heading and not heading.startswith(("证据台账", "台账规则", "Claims Ledger")):
                current_section = heading
            continue
        if not (line.startswith("|") and line.endswith("|")):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 5:
            continue

        # Separator line
        if all(all(ch in "-: " for ch in c) for c in cells):
            continue

        first_clean = cells[0].strip("`* ").lower()
        header_join = " ".join(c.strip("`* ").lower() for c in cells)
        if first_clean in ("id", "claim id") or "结论" in header_join or "core claim" in header_join:
            if "精确数字" in header_join or "强度" in header_join or "数据与记录出处" in header_join or len(cells) == 5:
                table_mode = "zh5"
            else:
                table_mode = "legacy6"
            continue

        is_zh5 = (table_mode == "zh5") or (table_mode == "" and len(cells) == 5)
        if is_zh5:
            cid = cells[0].strip("`* ")
            claim_text = cells[1].strip()
            metric = cells[2].strip("`* ")
            exp_ref = cells[3].strip("`* ")
            status_raw = cells[4].strip("`* ")
            target_sec = current_section or "主线台账"

            # Truncate overly long prose metrics cleanly for UI pill display while preserving numbers
            metric_numbers = re.findall(r"\d+(?:\.\d+)?%|\b\d+/\d+\b|\b0\.\d{2,}\b", metric)
            in_manuscript = any(tok.lower() in tex_lower for tok in metric_numbers)
            if not in_manuscript and target_sec:
                sec_tokens = [tok.strip().lower() for tok in re.split(r"[/,;：:（）()\s]+", target_sec) if len(tok.strip()) >= 3]
                in_manuscript = any(tok in tex_lower for tok in sec_tokens)

            # Check datas/README.md or linked files on disk
            run_tokens = [tok.strip().lower() for tok in re.findall(r"[A-Za-z0-9_.-]{3,}", exp_ref)]
            has_data_trace = bool(datas_text) and any(tok in datas_text for tok in run_tokens)
            if not has_data_trace:
                for lm in re.finditer(r"\]\(([^)#]+)", exp_ref):
                    rel = lm.group(1).strip()
                    if any((base / rel).exists() for base in (docs_dir, project_root, manuscript_dir)):
                        has_data_trace = True
                        break

            metric_display = metric if len(metric) <= 90 else (metric[:87].rstrip() + "...")
        else:
            cid = cells[0].strip("`* ")
            claim_text = cells[1]
            exp_ref = cells[2].strip("`* ")
            metric_display = cells[3].strip("`* ")
            status_raw = cells[4].strip("`* ")
            target_sec = cells[5] if len(cells) >= 6 else current_section

            sec_tokens = [tok.strip().lower() for tok in re.split(r"[/,;]+", target_sec) if len(tok.strip()) >= 3]
            in_manuscript = any(tok in tex_lower for tok in sec_tokens) or (
                bool(metric_display) and metric_display.strip("%+- ") in tex_lower
            )
            run_tokens = [tok.strip().lower() for tok in re.findall(r"[A-Za-z0-9_.-]{3,}", exp_ref)]
            has_data_trace = bool(datas_text) and any(tok in datas_text for tok in run_tokens)

        status_low = status_raw.lower()
        verified = status_raw.strip().upper() == "A" or any(
            w in status_low for w in ("verified", "done", "pass", "已验证", "完成", "已证")
        )
        if verified and in_manuscript and (has_data_trace or not (manuscript_dir / "datas").is_dir()):
            health = "green"
        elif verified or in_manuscript or has_data_trace or status_raw.strip().upper() == "B":
            health = "amber"
        else:
            health = "red"

        rows.append(
            {
                "id": cid,
                "claim": claim_text,
                "experiment": exp_ref,
                "metric": metric_display,
                "ledger_status": status_raw,
                "target_section": target_sec,
                "in_manuscript": in_manuscript,
                "has_data_trace": has_data_trace,
                "health": health,
            }
        )
    return rows


def analyze_paper_insights(
    ws: WorkspacePaths,
    manuscript_name: str,
    todo_doc: dict,
    compile_status: dict,
    diff_tex_path: Path | None,
    baselines: dict | None = None,
) -> dict:
    """Compute visual command-center insights for the active manuscript without mutating files."""
    manuscript_dir = (ws.manuscripts_dir / manuscript_name).resolve()
    entry = find_entry_tex(manuscript_dir)
    if entry is None:
        raise FileNotFoundError(f"未找到稿件入口 .tex: {manuscript_dir}")

    raw_flat = flatten_tex(entry, root_dir=manuscript_dir)
    stripped_tex = _strip_comments(raw_flat)
    companions = scan_companion_files(manuscript_dir, entry.name)
    todo_items = list(todo_doc.get("items") or [])
    diff_hunks = extract_diff_hunks(diff_tex_path) if (diff_tex_path and diff_tex_path.is_file()) else []
    linkage = compute_rebuttal_linkage(todo_items, diff_hunks)

    # 1. Pre-Flight 6-point readiness lights
    datas_dir = manuscript_dir / "datas"
    datas_readme = datas_dir / "README.md"
    if not datas_dir.is_dir():
        datas_check = {
            "id": "datas_lineage",
            "title": "数据溯源 (datas/README.md)",
            "status": "pass",
            "summary": "未单独设立 datas/ 目录（或数据已内置）",
            "details": [],
        }
    elif not datas_readme.is_file():
        datas_check = {
            "id": "datas_lineage",
            "title": "数据溯源 (datas/README.md)",
            "status": "warn",
            "summary": "存在 datas/ 目录但缺少 README.md",
            "details": ["建议补充 datas/README.md 说明原始数据来源与预处理脚本，避免返修阶段无法溯源。"],
        }
    else:
        datas_check = {
            "id": "datas_lineage",
            "title": "数据溯源 (datas/README.md)",
            "status": "pass",
            "summary": "已配置 datas/README.md 数据来源说明",
            "details": [],
        }

    rdocs = scan_research_docs(ws.project_root)
    built_docs = [d["filename"] for d in rdocs if d["exists"]]
    missing_docs = [d["filename"] for d in rdocs if not d["exists"]]
    docs_check = {
        "id": "research_docs",
        "title": "科研三文档完备度",
        "status": "pass" if len(built_docs) == 3 else ("warn" if built_docs else "warn"),
        "summary": f"已建立 {len(built_docs)}/3 份核心文档",
        "details": [f"待补建: {', '.join(missing_docs)}"] if missing_docs else ["主文档 / 台账 / 待办均已齐备。"],
    }

    c_state = str(compile_status.get("state") or "idle")
    c_errs = list(compile_status.get("errors") or [])
    if c_state == "error" or c_errs:
        compile_check = {
            "id": "compile_health",
            "title": "沙盒编译健康度",
            "status": "fail",
            "summary": f"编译存在 {len(c_errs)} 处错误",
            "details": [f"{e.get('file') or 'LaTeX'}:{e.get('line') or ''} {e.get('message', '')}".strip() for e in c_errs[:5]],
        }
    elif compile_status.get("has_clean") or compile_status.get("has_diff"):
        compile_check = {
            "id": "compile_health",
            "title": "沙盒编译健康度",
            "status": "pass",
            "summary": "最新 Clean / Diff PDF 已就绪且无错误",
            "details": [],
        }
    else:
        compile_check = {
            "id": "compile_health",
            "title": "沙盒编译健康度",
            "status": "warn",
            "summary": "尚未在当前工作台执行编译验证",
            "details": ["点击右上角「编译 / 刷新预览」即可验证干净构建。"],
        }

    preflight = [
        _check_anonymity(stripped_tex),
        _check_highlights(manuscript_dir, companions),
        _check_citations(stripped_tex, manuscript_dir, ws.manuscripts_dir),
        datas_check,
        docs_check,
        compile_check,
    ]

    # 2. Anti-Appendix-Bias Radar
    appendix_radar = _build_appendix_radar(stripped_tex, diff_hunks, todo_items)

    # 3. Claim-Evidence Traceability Matrix
    claim_matrix = _build_claim_matrix(ws.project_root, manuscript_dir, stripped_tex)

    # 4. Interactive Rebuttal Split-Lens
    hunk_map = {h["id"]: h for h in diff_hunks}
    lens_todos = []
    for item in todo_items:
        linked_ids = list(item.get("linked_hunks") or [])
        lens_todos.append(
            {
                **item,
                "scope": _scope_for_todo(item),
                "linked_hunk_details": [hunk_map[hid] for hid in linked_ids if hid in hunk_map],
            }
        )
    orphan_ids = set(linkage.get("orphan_hunks") or [])
    rebuttal_lens = {
        "has_diff": bool(diff_tex_path and diff_tex_path.is_file()),
        "summary": linkage.get("summary", {}),
        "todos": lens_todos,
        "orphan_hunks": [h for h in diff_hunks if h["id"] in orphan_ids],
    }

    # 5. Multi-Submission Evolution
    siblings: list[dict] = []
    if ws.single_manuscript is not None:
        siblings.append({"name": ws.single_manuscript.name, "active": True, "entry_tex": entry.name})
    elif ws.manuscripts_dir.is_dir():
        for sub in sorted(ws.manuscripts_dir.iterdir(), key=lambda p: p.name.lower()):
            if not sub.is_dir() or sub.name.startswith((".", "_")):
                continue
            sub_entry = find_entry_tex(sub)
            if sub_entry:
                siblings.append({"name": sub.name, "active": sub.name == manuscript_name, "entry_tex": sub_entry.name})

    base_obj = baselines or {}
    milestones = [b for b in (base_obj.get("git") or []) if b.get("kind") == "tag"][:6]
    if not milestones:
        milestones = list((base_obj.get("git") or [])[:5])

    return {
        "manuscript": manuscript_name,
        "entry_tex": entry.name,
        "preflight": preflight,
        "appendix_radar": appendix_radar,
        "claim_matrix": claim_matrix,
        "rebuttal_lens": rebuttal_lens,
        "evolution": {
            "submissions": siblings,
            "archives": list(base_obj.get("archive") or []),
            "git_milestones": milestones,
        },
    }
