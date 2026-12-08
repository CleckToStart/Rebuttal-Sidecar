"""Visual Command Center analyzers: pre-flight checks, anti-appendix radar, claim matrix, and rebuttal lens."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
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
_NON_PROSE_ENV_RE = re.compile(
    r"\\begin\{(tabular\*?|tabularx|longtable|verbatim|lstlisting|minted)\}.*?\\end\{\1\}",
    re.DOTALL,
)
_CELL_DASH_RE = re.compile(r"(&\s*---+\s*(?=&|\\\\))|(?:^|\\\\)\s*---+\s*&")
_CAPTION_RE = re.compile(r"\\caption(?:\[[^\]]*\])?\{((?:[^{}]|\{[^{}]*\})*)\}", re.DOTALL)
_LABEL_RE = re.compile(r"\\label\{([^}]+)\}")

INSIGHTS_OVERRIDE_FILENAME = ".rebuttal_insights_override.json"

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
    r"(\\(?:hat|bar|tilde|vec)\s*\{?\\?(?:alpha|beta|gamma|lambda|tau|T)\}?|"
    r"\\?(?:alpha|beta|gamma|lambda|tau|temperature|lr|learning_rate|weight|epochs?|batch_size|T))"
    r"(?:\s*_\s*(\{[^{}]+\}|[A-Za-z0-9]+))?"
    r"\s*=\s*([0-9]+(?:\.[0-9]+)?(?:e-?[0-9]+)?)",
    re.IGNORECASE,
)

_APPENDIX_STAT_SIGNAL_RE = re.compile(
    r"(\\pm|±|\bstd\b|s\.d\.|\bsd\b|\bci\b|confidence|wilson|clopper|pearson|"
    r"p-value|\$p\$|\bp\s*[<>=]|median|\biqr\b|quantile|bootstrap|upper\s+bound|"
    r"interval|\d+(?:\.\d+)?--\d+(?:\.\d+)?|exploratory|illustrative|"
    r"hyperparameter|notation|pricing|\bcost\b|\bbudget\b|exact\s+count|manifest)",
    re.IGNORECASE,
)


def _strip_comments(tex: str) -> str:
    return _COMMENT_RE.sub("", tex)


def _strip_non_prose_envs(tex: str) -> str:
    cleaned = _NON_PROSE_ENV_RE.sub(" ", tex)
    cleaned = _CELL_DASH_RE.sub(" ", cleaned)
    return cleaned


def _normalize_param_key(symbol_raw: str, subscript_raw: str | None) -> str:
    sym = re.sub(r"\s+", "", symbol_raw or "")
    sym_low = sym.lstrip("\\").lower()
    if sym.startswith("\\hat"):
        base = "hat_" + re.sub(r"^\\hat\{?|\\|\}$", "", sym).lower()
    elif sym.startswith("\\bar"):
        base = "bar_" + re.sub(r"^\\bar\{?|\\|\}$", "", sym).lower()
    elif sym.startswith("\\tilde"):
        base = "tilde_" + re.sub(r"^\\tilde\{?|\\|\}$", "", sym).lower()
    elif sym.startswith("\\vec"):
        base = "vec_" + re.sub(r"^\\vec\{?|\\|\}$", "", sym).lower()
    else:
        base = sym_low
    if subscript_raw:
        sub = subscript_raw.strip("{}").strip()
        sub = re.sub(r"\\(?:mathrm|text|mathbf|mathit)\{([^{}]+)\}", r"\1", sub)
        sub = re.sub(r"\s+", "", sub).lower()
        if sub:
            return f"{base}_{{{sub}}}"
    return base


def _describe_table_name(tbl_body: str, fallback_idx: int) -> tuple[str, str]:
    lbl_m = _LABEL_RE.search(tbl_body)
    cap_m = _CAPTION_RE.search(tbl_body)
    label = lbl_m.group(1).strip() if lbl_m else f"app_table_{fallback_idx}"
    cap = ""
    if cap_m:
        cap = re.sub(r"\\[a-zA-Z]+\*?|\{|\}", " ", cap_m.group(1))
        cap = re.sub(r"\s+", " ", cap).strip()
    display = f"附录表 {fallback_idx} ({label})" if lbl_m else (f"附录表 {fallback_idx}: {cap[:32]}" if cap else f"附录表 {fallback_idx}")
    return label, display


def load_insights_overrides(manuscript_dir: Path) -> dict:
    """Load AI-verified finding dismissals stored under manuscript_dir/.rebuttal_insights_override.json."""
    path = manuscript_dir / INSIGHTS_OVERRIDE_FILENAME
    if not path.is_file():
        return {"dismissed": {}}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        dismissed = raw.get("dismissed") if isinstance(raw, dict) else {}
        return {"dismissed": dict(dismissed) if isinstance(dismissed, dict) else {}}
    except (OSError, json.JSONDecodeError):
        return {"dismissed": {}}


def save_insight_override(
    manuscript_dir: Path,
    finding_id: str,
    action: str = "dismiss",
    reason: str = "",
    resolved_by: str = "ai",
) -> dict:
    """Persist an AI verification decision (dismiss or restore) for a static fast-screen finding."""
    fid = str(finding_id or "").strip()
    if not fid:
        raise ValueError("finding_id 不能为空")
    act = str(action or "dismiss").strip().lower()
    if act not in ("dismiss", "restore"):
        raise ValueError("action 仅支持 'dismiss' 或 'restore'")

    data = load_insights_overrides(manuscript_dir)
    dismissed = dict(data.get("dismissed") or {})
    if act == "dismiss":
        dismissed[fid] = {
            "reason": str(reason or "").strip() or "AI 核查源码后确认为静态规则误报或合理设置",
            "resolved_by": str(resolved_by or "ai").strip() or "ai",
            "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
    else:
        dismissed.pop(fid, None)

    out = {"version": 1, "dismissed": dismissed}
    path = manuscript_dir / INSIGHTS_OVERRIDE_FILENAME
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    return out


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
        is_open = any(
            tok in low
            for tok in (
                "intro",
                "relat",
                "method",
                "prelim",
                "approach",
                "framework",
                "problem",
                "background",
                "setup",
                "formulation",
                "theory",
                "overview",
                "motivation",
                "design",
            )
        )
        s["zone_role"] = "opening" if is_open else "results"
        if is_open:
            opening_words += s["words"]
    if opening_words == 0 and main_secs:
        half = max(1, len(main_secs) // 2)
        for idx, s in enumerate(main_secs):
            s["zone_role"] = "opening" if idx < half else "results"
        opening_words = sum(s["words"] for s in main_secs[:half])
    for s in app_secs:
        s["zone_role"] = "appendix"
    results_words = max(0, main_words - opening_words)

    def _scan_ai_tells(text: str, zone: str) -> list[dict]:
        prose = _strip_non_prose_envs(text)
        low = prose.lower()
        hits: list[dict] = []
        for term in AI_BUZZWORDS:
            cnt = len(re.findall(r"\b" + re.escape(term) + r"\b", low))
            if cnt > 0:
                hits.append({"term": term, "count": cnt, "zone": zone})
        dash_cnt = prose.count("---") + prose.count("\u2014")
        if dash_cnt >= 3:
            hits.append({"term": "em-dash (--- / —)", "count": dash_cnt, "zone": zone})
        return hits

    ai_tells = _scan_ai_tells(main_tex, "main") + _scan_ai_tells(app_tex, "appendix")

    def _extract_params(text: str) -> dict[str, set[str]]:
        out: dict[str, set[str]] = {}
        for pm in _PARAM_ASSIGN_RE.finditer(text):
            key = _normalize_param_key(pm.group(1), pm.group(2))
            if not key:
                continue
            out.setdefault(key, set()).add(pm.group(3))
        return out

    main_params = _extract_params(main_tex)
    app_params = _extract_params(app_tex)
    param_warnings: list[str] = []
    structured_findings: list[dict] = []

    for k, app_vals in app_params.items():
        if k in main_params and app_vals != main_params[k]:
            main_vals = main_params[k]
            missing_in_app = sorted(main_vals - app_vals)
            extra_in_app = sorted(app_vals - main_vals)
            is_subset = not missing_in_app and bool(extra_in_app)
            sev = "info" if is_subset else "warn"
            msg = f"参数 `{k}` 在正文中为 {', '.join(sorted(main_vals))}，在附录中为 {', '.join(sorted(app_vals))}"
            if is_subset:
                msg += "（正文为附录子集，请确认是否为消融扩展或下标区分）"
            param_warnings.append(msg)
            structured_findings.append(
                {
                    "id": f"param:{k}",
                    "category": "param_consistency",
                    "severity": sev,
                    "zone": "cross",
                    "title": f"参数 `{k}` 正文与附录取值不完全重合",
                    "detail": msg,
                }
            )

    flagged_tables: list[tuple[str, str]] = []
    for tbl_idx, tm in enumerate(_TABLE_ENV_RE.finditer(app_tex), start=1):
        tbl = tm.group(1)
        if not _APPENDIX_STAT_SIGNAL_RE.search(tbl):
            lbl, disp = _describe_table_name(tbl, tbl_idx)
            flagged_tables.append((lbl, disp))
    if flagged_tables:
        names_preview = "、".join(disp for _, disp in flagged_tables[:5])
        summary_msg = f"附录中有 {len(flagged_tables)} 个表格（{names_preview}）未见显著 ±/std/CI/p 值或 Exploratory 说明。"
        param_warnings.append(summary_msg)
        for lbl, disp in flagged_tables:
            structured_findings.append(
                {
                    "id": f"table:{lbl}",
                    "category": "appendix_table_stats",
                    "severity": "warn",
                    "zone": "appendix",
                    "title": f"{disp} 缺少统计变异性或说明标注",
                    "detail": "检查该表是否需要补充 ±SD/CI/p 值，或属于固定计数/超参数/探索性表（若是可调用 resolve_insight_finding 标记误报）。",
                }
            )

    for at in ai_tells:
        structured_findings.append(
            {
                "id": f"ai_tell:{at['zone']}:{at['term']}",
                "category": "ai_tell",
                "severity": "info",
                "zone": at["zone"],
                "title": f"{at['zone']} 存在高频 AI 腔调或符号 `{at['term']}` (×{at['count']})",
                "detail": f"散文部分检测到 {at['count']} 次 `{at['term']}`，请确认是否需要替换为更自然的学术表达。",
            }
        )

    all_secs = (main_secs + app_secs)[:18]
    max_words = max([s["words"] for s in all_secs] or [1])
    max_hunks = max([s["hunks"] for s in all_secs] or [1])
    for s in all_secs:
        s["word_pct"] = round((s["words"] / max(1, max_words)) * 100)
        s["heat_pct"] = round((s["hunks"] / max(1, max_hunks)) * 100) if s["hunks"] > 0 else 0

    main_todos = sum(1 for t in todo_items if _scope_for_todo(t) == "main")
    app_todos = sum(1 for t in todo_items if _scope_for_todo(t) == "appendix")

    return {
        "has_appendix": bool(app_tex.strip()),
        "main_words": main_words,
        "appendix_words": app_words,
        "opening_pct": round((opening_words / total_words) * 100),
        "results_pct": round((results_words / total_words) * 100),
        "appendix_pct": round((app_words / total_words) * 100),
        "max_words": max_words,
        "max_hunks": max_hunks,
        "sections": all_secs,
        "ai_tells": ai_tells,
        "param_warnings": param_warnings,
        "structured_findings": structured_findings,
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


def _clean_md_inline(text: str) -> str:
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", str(text or ""))
    s = s.replace("**", "").replace("`", "")
    return re.sub(r"\s+", " ", s).strip()


def _build_docs_board(project_root: Path) -> dict:
    """Parse docs/claims_ledger.md and docs/todo.md into structured cards for the user Board tab."""
    ledger_path = project_root / "docs" / "claims_ledger.md"
    todo_path = project_root / "docs" / "todo.md"

    ledger_sections: list[dict] = []
    ledger_counts = {"total": 0, "A": 0, "B": 0, "C": 0, "已证": 0, "other": 0}
    ledger_updated = ""
    if ledger_path.is_file():
        cur_sec: dict | None = None
        table_mode = ""
        lines = ledger_path.read_text(encoding="utf-8", errors="replace").splitlines()
        for raw in lines:
            s = raw.strip()
            if not s or s == "---":
                continue
            if not ledger_updated and ("更新" in s or "updated" in s.lower()) and not s.startswith(("#", "|", ">")):
                ledger_updated = _clean_md_inline(s)[:160]
                continue
            if s.startswith("#"):
                heading = s.lstrip("#").strip()
                if heading and not heading.startswith(("证据台账", "台账规则", "Claims Ledger")):
                    cur_sec = {"title": heading, "items": [], "notes": []}
                    ledger_sections.append(cur_sec)
                    table_mode = ""
                continue
            if s.startswith("|") and s.endswith("|"):
                cells = [c.strip() for c in s.strip("|").split("|")]
                if len(cells) < 5 or all(all(ch in "-: " for ch in c) for c in cells):
                    continue
                first_clean = cells[0].strip("`* ").lower()
                header_join = " ".join(c.strip("`* ").lower() for c in cells)
                if first_clean in ("id", "claim id") or "结论" in header_join or "core claim" in header_join:
                    table_mode = "zh5" if ("精确数字" in header_join or "强度" in header_join or len(cells) == 5) else "legacy6"
                    continue
                if cur_sec is None:
                    cur_sec = {"title": "证据条目", "items": [], "notes": []}
                    ledger_sections.append(cur_sec)
                is_zh5 = (table_mode == "zh5") or (table_mode == "" and len(cells) == 5)
                if is_zh5:
                    cid = cells[0].strip("`* ")
                    claim = _clean_md_inline(cells[1])
                    metric = _clean_md_inline(cells[2])
                    source = _clean_md_inline(cells[3])
                    strength = cells[4].strip("`* ")
                else:
                    cid = cells[0].strip("`* ")
                    claim = _clean_md_inline(cells[1])
                    metric = _clean_md_inline(cells[3])
                    source = _clean_md_inline(cells[2])
                    strength = cells[4].strip("`* ")
                if not cid:
                    continue
                cur_sec["items"].append(
                    {
                        "id": cid,
                        "claim": claim,
                        "metric": metric,
                        "source": source,
                        "strength": strength,
                    }
                )
                ledger_counts["total"] += 1
                st_norm = strength.strip()
                if st_norm in ("A", "B", "C", "已证"):
                    ledger_counts[st_norm] += 1
                else:
                    ledger_counts["other"] += 1
            elif cur_sec is not None and s.startswith(("- ", "* ")):
                cur_sec["notes"].append(_clean_md_inline(s[2:]))

    todo_summary = ""
    todo_completed: list[dict] = []
    todo_active: list[dict] = []
    todo_decisions: list[dict] = []
    if todo_path.is_file():
        zone = "active"
        sub_prio = "P2"
        last_item: dict | None = None
        for raw in todo_path.read_text(encoding="utf-8", errors="replace").splitlines():
            s = raw.strip()
            if not s or s == "---":
                continue
            if not todo_summary and ("更新" in s or "阶段" in s) and not s.startswith(("#", "-", ">")):
                todo_summary = _clean_md_inline(s)[:180]
                continue
            if s.startswith("## "):
                h = s[3:].strip()
                if "已完成" in h or "封板" in h:
                    zone = "completed"
                elif "决策" in h or "待确认" in h:
                    zone = "decisions"
                else:
                    zone = "active"
                last_item = None
                continue
            if s.startswith("### "):
                pm = re.search(r"\b(P[0-9]+)\b", s)
                sub_prio = pm.group(1) if pm else "P2"
                last_item = None
                continue
            m_chk = re.match(r"^-\s+\[([ xX])\]\s+(.+)$", raw.strip())
            if m_chk:
                checked = m_chk.group(1).lower() == "x"
                title_clean = _clean_md_inline(m_chk.group(2))
                pm = re.search(r"\b(P[0-9]+(?:\.[0-9]+)?)\b", title_clean)
                prio = pm.group(1).split(".")[0] if pm else sub_prio
                entry = {"priority": prio, "title": title_clean, "checked": checked, "details": []}
                if zone == "decisions":
                    todo_decisions.append(entry)
                elif zone == "completed" or checked:
                    todo_completed.append(entry)
                else:
                    todo_active.append(entry)
                last_item = entry
                continue
            if raw.startswith(("  ", "\t")) and s.startswith(("- ", "* ")) and last_item is not None:
                last_item["details"].append(_clean_md_inline(s[2:]))

    return {
        "ledger": {
            "exists": ledger_path.is_file(),
            "updated": ledger_updated,
            "sections": [sec for sec in ledger_sections if sec["items"] or sec["notes"]],
            "counts": ledger_counts,
        },
        "todo": {
            "exists": todo_path.is_file(),
            "summary": todo_summary,
            "completed": todo_completed,
            "active": todo_active,
            "decisions": todo_decisions,
            "counts": {
                "completed": len(todo_completed),
                "active": len(todo_active),
                "decisions": len(todo_decisions),
            },
        },
    }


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

    # 3. Claim-Evidence Traceability Matrix (exposed to MCP/AI; hidden from user UI)
    claim_matrix = _build_claim_matrix(ws.project_root, manuscript_dir, stripped_tex)

    # 3b. Two-Layer AI Audit queue with persistent dismissals (.rebuttal_insights_override.json)
    overrides = load_insights_overrides(manuscript_dir)
    dismissed_map = dict(overrides.get("dismissed") or {})
    all_findings: list[dict] = list(appendix_radar.get("structured_findings") or [])
    for crow in claim_matrix:
        if crow.get("health") != "green":
            all_findings.append(
                {
                    "id": f"claim:{crow['id']}",
                    "category": "claim_alignment",
                    "severity": "warn" if crow.get("health") == "red" else "info",
                    "zone": "claims",
                    "title": f"台账主张 `{crow['id']}` 状态为 {crow.get('health')}",
                    "detail": (
                        f"{crow.get('claim', '')[:80]} | ledger={crow.get('ledger_status')} | "
                        f"in_manuscript={crow.get('in_manuscript')} | data_trace={crow.get('has_data_trace')}"
                    ),
                }
            )

    active_findings: list[dict] = []
    dismissed_findings: list[dict] = []
    for f in all_findings:
        fid = f["id"]
        if fid in dismissed_map:
            meta = dismissed_map[fid] if isinstance(dismissed_map[fid], dict) else {}
            dismissed_findings.append({**f, "dismiss_meta": meta})
        else:
            active_findings.append(f)

    ai_audit = {
        "active_findings": active_findings,
        "dismissed_findings": dismissed_findings,
        "counts": {
            "active": len(active_findings),
            "dismissed": len(dismissed_findings),
            "total": len(all_findings),
        },
    }

    # 3c. Structured User-Facing Ledger & TODO Board
    docs_board = _build_docs_board(ws.project_root)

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
        "ai_audit": ai_audit,
        "docs_board": docs_board,
        "rebuttal_lens": rebuttal_lens,
        "evolution": {
            "submissions": siblings,
            "archives": list(base_obj.get("archive") or []),
            "git_milestones": milestones,
        },
    }
