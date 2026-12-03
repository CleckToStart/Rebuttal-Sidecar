"""MCP-delegated bilingual EN<->ZH LaTeX segment extraction, storage, and export."""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from diff_engine import flatten_tex
from scanner import find_entry_tex

BILINGUAL_FILENAME = ".rebuttal_bilingual.json"

_COMMENT_RE = re.compile(r"(?<!\\)%.*$", re.MULTILINE)
_DOC_BEGIN_RE = re.compile(r"\\begin\{document\}")
_DOC_END_RE = re.compile(r"\\end\{document\}")
_TITLE_RE = re.compile(r"\\title(?:\[[^\]]*\])?\{((?:[^{}]|\{[^{}]*\})*)\}")
_ABSTRACT_RE = re.compile(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", re.DOTALL)
_APPENDIX_RE = re.compile(r"\\appendix\b|\\begin\{appendices\}")
_HEADING_RE = re.compile(r"^\\(section|subsection|subsubsection|paragraph)\*?\{((?:[^{}]|\{[^{}]*\})*)\}$")
_CAPTION_RE = re.compile(r"\\caption(?:\[[^\]]*\])?\{((?:[^{}]|\{[^{}]*\})*)\}")
_ENV_BLOCK_RE = re.compile(r"\\begin\{(figure\*?|table\*?|algorithm\*?)\}(.*?)\\end\{\1\}", re.DOTALL)
_NOISE_ENV_RE = re.compile(r"\\(maketitle|tableofcontents|newpage|clearpage|vspace\*?\{[^}]*\}|hspace\*?\{[^}]*\})")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean_tex_inline(text: str) -> str:
    s = re.sub(r"\\(?:textbf|textit|emph|underline|texttt|textrm)\{([^{}]*)\}", r"\1", text)
    s = re.sub(r"\\label\{[^}]*\}", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _split_blocks(chunk: str) -> list[str]:
    """Split a TeX body region into logical paragraph/heading blocks."""
    lines = chunk.splitlines()
    blocks: list[str] = []
    buf: list[str] = []

    def _flush() -> None:
        if buf:
            joined = " ".join(x.strip() for x in buf if x.strip())
            if joined:
                blocks.append(joined)
            buf.clear()

    for raw in lines:
        stripped = raw.strip()
        if not stripped:
            _flush()
            continue
        if _HEADING_RE.match(stripped) or _APPENDIX_RE.match(stripped):
            _flush()
            blocks.append(stripped)
            continue
        buf.append(stripped)
    _flush()
    return blocks


def extract_bilingual_segments(manuscript_dir: Path, entry_tex_name: str = "") -> tuple[str, list[dict]]:
    """Flatten entry .tex and extract ordered EN segments suitable for faithful translation."""
    entry = find_entry_tex(manuscript_dir, entry_tex_name)
    if entry is None:
        raise FileNotFoundError(f"未在 {manuscript_dir} 中找到包含 \\documentclass 的主稿入口")

    raw_flat = flatten_tex(entry, root_dir=manuscript_dir)
    stripped = _COMMENT_RE.sub("", raw_flat)

    segments: list[dict] = []
    idx = 0

    def _add(kind: str, en_text: str, section: str, zone: str, level: int = 0) -> None:
        nonlocal idx
        clean = _clean_tex_inline(en_text)
        if not clean:
            return
        idx += 1
        sid = f"S{idx:03d}"
        h = hashlib.sha1(clean.encode("utf-8")).hexdigest()[:12]
        segments.append(
            {
                "id": sid,
                "kind": kind,
                "level": level,
                "zone": zone,
                "section": section,
                "en_text": clean,
                "source_hash": h,
            }
        )

    m_title = _TITLE_RE.search(stripped)
    if m_title:
        _add("title", m_title.group(1), section="Title", zone="main", level=0)

    b_m = _DOC_BEGIN_RE.search(stripped)
    e_m = _DOC_END_RE.search(stripped, b_m.end() if b_m else 0)
    body = stripped[(b_m.end() if b_m else 0) : (e_m.start() if e_m else len(stripped))]

    abs_m = _ABSTRACT_RE.search(body)
    if abs_m:
        for para in _split_blocks(abs_m.group(1)):
            _add("abstract", para, section="Abstract", zone="main", level=1)
        body = body[: abs_m.start()] + "\n\n" + body[abs_m.end() :]

    # Replace float blocks (figure/table/algorithm) with readable caption markers so TikZ/tabular noise isn't sent as prose.
    def _float_repl(match: re.Match[str]) -> str:
        env = match.group(1).rstrip("*")
        inner = match.group(2)
        cap_m = _CAPTION_RE.search(inner)
        if cap_m:
            return f"\n\n[{env.title()} Caption] {_clean_tex_inline(cap_m.group(1))}\n\n"
        return "\n\n"

    body = _ENV_BLOCK_RE.sub(_float_repl, body)
    body = _NOISE_ENV_RE.sub("", body)

    current_section = "Body"
    zone = "main"
    level_map = {"section": 1, "subsection": 2, "subsubsection": 3, "paragraph": 4}

    for blk in _split_blocks(body):
        if _APPENDIX_RE.match(blk):
            zone = "appendix"
            current_section = "Appendix"
            continue
        hm = _HEADING_RE.match(blk)
        if hm:
            cmd = hm.group(1)
            heading_txt = _clean_tex_inline(hm.group(2))
            if heading_txt:
                current_section = heading_txt
                _add("heading", heading_txt, section=current_section, zone=zone, level=level_map.get(cmd, 2))
            continue
        if blk.startswith("\\bibliography") or blk.startswith("\\bibliographystyle") or blk.startswith("\\begin{thebibliography}"):
            break
        # Skip pure LaTeX setup macros without prose
        if blk.startswith("\\") and len(re.sub(r"\\[a-zA-Z]+\*?(\{[^}]*\})?", "", blk).strip()) < 3:
            continue
        _add("paragraph", blk, section=current_section, zone=zone, level=0)

    return entry.name, segments


def _bilingual_json_path(manuscript_dir: Path) -> Path:
    return manuscript_dir / BILINGUAL_FILENAME


def _zh_markdown_path(manuscript_dir: Path, entry_tex_name: str) -> Path:
    stem = Path(entry_tex_name or "main.tex").stem
    return manuscript_dir / f"{stem}_zh.md"


def _read_saved_records(path: Path) -> dict[str, dict]:
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    items = raw.get("segments") if isinstance(raw, dict) else {}
    return items if isinstance(items, dict) else {}


def _render_standard_zh_markdown(entry_name: str, merged_segments: list[dict], mode: str = "zh_only") -> str:
    lines: list[str] = []
    if mode == "side_by_side":
        lines.append(f"# 中英对照稿 ({entry_name})")
    else:
        title_seg = next((s for s in merged_segments if s["kind"] == "title"), None)
        title_text = (title_seg.get("zh_text") or title_seg.get("en_text")) if title_seg else entry_name
        lines.append(f"# {title_text}")
    lines.append("")
    lines.append(f"> Source Entry: `{entry_name}` · Updated: `{_utc_now_iso()}`")
    lines.append("")

    abstract_started = False
    for seg in merged_segments:
        sid = seg["id"]
        kind = seg["kind"]
        en_t = seg["en_text"]
        zh_t = seg["zh_text"].strip()
        if mode == "zh_only":
            if kind == "title":
                continue
            if kind == "abstract":
                if not abstract_started:
                    lines.append("## 摘要 (Abstract)")
                    lines.append("")
                    abstract_started = True
                lines.append(f"<!-- RS-SEG: {sid} -->")
                lines.append(zh_t or f"[待翻译] {en_t}")
                lines.append("")
            elif kind == "heading":
                prefix = "#" * min(4, max(2, int(seg.get("level") or 2) + 1))
                lines.append(f"{prefix} {zh_t or en_t}")
                lines.append("")
            else:
                lines.append(f"<!-- RS-SEG: {sid} -->")
                lines.append(zh_t or f"[待翻译] {en_t}")
                lines.append("")
        else:
            lines.append(f"### [{sid}] {seg['section']} ({'附录' if seg['zone'] == 'appendix' else '正文'})")
            lines.append("")
            lines.append(f"- **EN**: {en_t}")
            lines.append(f"- **ZH**: {zh_t or '*（待翻译）*'}")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def load_bilingual_state(manuscript_dir: Path, entry_tex_name: str = "") -> dict:
    """Merge extracted English segments with saved translations and compute status counts."""
    resolved_entry, base_segments = extract_bilingual_segments(manuscript_dir, entry_tex_name)
    saved = _read_saved_records(_bilingual_json_path(manuscript_dir))
    zh_md = _zh_markdown_path(manuscript_dir, resolved_entry)

    merged: list[dict] = []
    translated = 0
    stale = 0
    untranslated = 0

    for seg in base_segments:
        rec = saved.get(seg["id"], {})
        zh_text = str(rec.get("zh_text") or "").strip()
        saved_hash = str(rec.get("source_hash") or "")
        if not zh_text:
            status = "untranslated"
            untranslated += 1
        elif saved_hash == seg["source_hash"]:
            status = "translated"
            translated += 1
        else:
            status = "stale"
            stale += 1

        merged.append(
            {
                **seg,
                "zh_text": zh_text,
                "status": status,
                "updated_at": str(rec.get("updated_at") or ""),
            }
        )

    total = len(merged)
    coverage_pct = round((translated / total) * 100) if total else 0
    return {
        "manuscript": manuscript_dir.name,
        "entry_tex": resolved_entry,
        "zh_markdown_path": str(zh_md),
        "zh_markdown_rel": zh_md.name,
        "zh_markdown_exists": zh_md.is_file(),
        "summary": {
            "total": total,
            "translated": translated,
            "stale": stale,
            "untranslated": untranslated,
            "coverage_pct": coverage_pct,
        },
        "segments": merged,
    }


def save_bilingual_translations(
    manuscript_dir: Path,
    translations: list[dict],
    entry_tex_name: str = "",
    export_markdown: bool = True,
) -> dict:
    """Atomically store EN->ZH segment translations and export standard Chinese Markdown."""
    if not isinstance(translations, list):
        raise ValueError("translations 必须为数组")

    resolved_entry, base_segments = extract_bilingual_segments(manuscript_dir, entry_tex_name)
    seg_by_id = {s["id"]: s for s in base_segments}
    json_path = _bilingual_json_path(manuscript_dir)
    existing = _read_saved_records(json_path)

    now = _utc_now_iso()
    updated_ids: list[str] = []
    for item in translations:
        if not isinstance(item, dict):
            continue
        sid = str(item.get("id") or "").strip()
        if sid not in seg_by_id:
            raise ValueError(f"未找到段落 ID: {sid}")
        zh_text = str(item.get("zh_text") or "").strip()
        seg = seg_by_id[sid]
        if zh_text:
            existing[sid] = {
                "zh_text": zh_text,
                "source_hash": seg["source_hash"],
                "section": seg["section"],
                "kind": seg["kind"],
                "updated_at": now,
            }
        else:
            existing.pop(sid, None)
        updated_ids.append(sid)

    payload = {
        "manuscript": manuscript_dir.name,
        "entry_tex": resolved_entry,
        "updated_at": now,
        "segments": existing,
    }
    tmp_json = json_path.with_suffix(".json.tmp")
    tmp_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_json, json_path)

    state = load_bilingual_state(manuscript_dir, resolved_entry)
    if export_markdown:
        zh_md = _zh_markdown_path(manuscript_dir, resolved_entry)
        md_text = _render_standard_zh_markdown(resolved_entry, state["segments"], mode="zh_only")
        tmp_md = zh_md.with_suffix(".md.tmp")
        tmp_md.write_text(md_text, encoding="utf-8")
        os.replace(tmp_md, zh_md)
        state["zh_markdown_exists"] = True

    state["updated_ids"] = updated_ids
    return state


def export_bilingual_markdown(manuscript_dir: Path, mode: str = "zh_only", entry_tex_name: str = "") -> str:
    """Render clean Chinese Markdown or interleaved EN/ZH comparison Markdown."""
    state = load_bilingual_state(manuscript_dir, entry_tex_name)
    clean_mode = mode if mode in ("zh_only", "side_by_side") else "zh_only"
    return _render_standard_zh_markdown(state["entry_tex"], state["segments"], mode=clean_mode)
