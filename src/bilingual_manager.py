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
_ABSTRACT_RE = re.compile(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", re.DOTALL)
_APPENDIX_RE = re.compile(r"\\appendix\b|\\begin\{appendices\}")
_HEADING_RE = re.compile(r"^\\(section|subsection|subsubsection|paragraph)\*?\{((?:[^{}]|\{[^{}]*\})*)\}$")
_NOISE_ENV_RE = re.compile(r"\\(maketitle|tableofcontents|newpage|clearpage|vspace\*?\{[^}]*\}|hspace\*?\{[^}]*\})")

_BUILTIN_TEX_COMMANDS = {
    "section", "subsection", "subsubsection", "paragraph", "chapter", "part",
    "begin", "end", "item", "caption", "label", "cite", "citep", "citet",
    "citealp", "citealt", "ref", "eqref", "autoref", "cref", "Cref",
    "textbf", "textit", "emph", "underline", "texttt", "textrm", "textsc",
    "text", "mathbb", "mathcal", "mathbf", "boldsymbol", "bm", "frac", "sum",
    "prod", "int", "ge", "le", "neq", "approx", "times", "cdot", "alpha",
    "beta", "gamma", "delta", "epsilon", "theta", "lambda", "mu", "sigma",
    "tau", "phi", "psi", "omega", "title", "author", "date", "abstract",
    "includegraphics", "url", "href", "footnote",
}

_NON_PROSE_ENVS = (
    "icmlauthorlist",
    "CCSXML",
    "thebibliography",
    "comment",
    "filecontents",
    "filecontents*",
    "IEEEkeywords",
    "acks",
    "tikzpicture",
    "lstlisting",
)

# Balanced-brace commands stripped before paragraph extraction: name -> number of mandatory {...} args
_STRIP_CMD_SPECS: dict[str, int] = {
    # 2-arg template metadata / definitions
    "icmlsetsymbol": 2,
    "icmlauthor": 2,
    "icmlaffiliation": 2,
    "icmlcorrespondingauthor": 2,
    "setboolean": 2,
    "setlength": 2,
    "addtolength": 2,
    "setcounter": 2,
    "newcommand": 2,
    "renewcommand": 2,
    "providecommand": 2,
    # 1-arg metadata / external files / formatting setup
    "icmltitle": 1,
    "icmltitlerunning": 1,
    "icmlkeywords": 1,
    "printAffiliationsAndNotice": 1,
    "title": 1,
    "author": 1,
    "affil": 1,
    "affiliation": 1,
    "institute": 1,
    "email": 1,
    "address": 1,
    "date": 1,
    "thanks": 1,
    "keywords": 1,
    "titlerunning": 1,
    "authorrunning": 1,
    "runningtitle": 1,
    "runningauthor": 1,
    "ccsdesc": 1,
    "copyrightyear": 1,
    "acmYear": 1,
    "acmDOI": 1,
    "acmISBN": 1,
    "acmConference": 1,
    "acmBooktitle": 1,
    "setcopyright": 1,
    "pagestyle": 1,
    "thispagestyle": 1,
    "bibliographystyle": 1,
    "bibliography": 1,
    "addbibresource": 1,
    "nocite": 1,
    "externaldocument": 1,
    "graphicspath": 1,
    "hypersetup": 1,
    "lstset": 1,
    "pgfplotsset": 1,
    "vspace": 1,
    "hspace": 1,
    "includepdf": 1,
    "lstinputlisting": 1,
    "input": 1,
    "include": 1,
    "label": 1,
    "phantomsection": 1,
    "setlist": 1,
    # 0-arg layout/boilerplate macros
    "maketitle": 0,
    "tableofcontents": 0,
    "listoffigures": 0,
    "listoftables": 0,
    "newpage": 0,
    "clearpage": 0,
    "cleardoublepage": 0,
    "pagebreak": 0,
    "noindent": 0,
    "centering": 0,
    "raggedright": 0,
    "raggedleft": 0,
    "printbibliography": 0,
    "medskip": 0,
    "bigskip": 0,
    "smallskip": 0,
    "hfill": 0,
    "vfill": 0,
    "icmlEqualContribution": 0,
}

_FLOAT_BLOCK_RE = re.compile(r"\\begin\{(figure\*?|table\*?|algorithm\*?)\}(.*?)\\end\{\1\}", re.DOTALL)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _find_matching_delim(text: str, open_idx: int, open_ch: str, close_ch: str) -> int:
    if open_idx < 0 or open_idx >= len(text) or text[open_idx] != open_ch:
        return -1
    depth = 0
    i = open_idx
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _find_matching_brace(text: str, open_idx: int) -> int:
    return _find_matching_delim(text, open_idx, "{", "}")


def _find_matching_bracket(text: str, open_idx: int) -> int:
    return _find_matching_delim(text, open_idx, "[", "]")


def _extract_cmd_arg(text: str, cmd_names: tuple[str, ...]) -> str:
    """Extract first mandatory {...} argument for any named command with balanced braces."""
    pat = re.compile(r"\\(?:" + "|".join(re.escape(c) for c in cmd_names) + r")\b")
    pos = 0
    while pos < len(text):
        m = pat.search(text, pos)
        if not m:
            return ""
        idx = m.end()
        while idx < len(text) and text[idx].isspace():
            idx += 1
        if idx < len(text) and text[idx] == "[":
            b_end = _find_matching_bracket(text, idx)
            if b_end < 0:
                return ""
            idx = b_end + 1
            while idx < len(text) and text[idx].isspace():
                idx += 1
        if idx < len(text) and text[idx] == "{":
            c_end = _find_matching_brace(text, idx)
            if c_end > idx:
                return text[idx + 1 : c_end]
        pos = m.end()
    return ""


def _resolve_texorpdfstring(text: str) -> str:
    """Replace \\texorpdfstring{tex}{pdf} with tex using balanced braces."""
    pat = re.compile(r"\\texorpdfstring\b")
    out: list[str] = []
    pos = 0
    while pos < len(text):
        m = pat.search(text, pos)
        if not m:
            out.append(text[pos:])
            break
        out.append(text[pos : m.start()])
        i = m.end()
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text) or text[i] != "{":
            out.append(text[m.start() : m.end()])
            pos = m.end()
            continue
        end1 = _find_matching_brace(text, i)
        if end1 < 0:
            out.append(text[m.start() : m.end()])
            pos = m.end()
            continue
        first_arg = text[i + 1 : end1]
        j = end1 + 1
        while j < len(text) and text[j].isspace():
            j += 1
        if j < len(text) and text[j] == "{":
            end2 = _find_matching_brace(text, j)
            if end2 > j:
                out.append(first_arg)
                pos = end2 + 1
                continue
        out.append(first_arg)
        pos = end1 + 1
    return "".join(out)


def _clean_macro_body(body: str) -> str:
    s = _resolve_texorpdfstring(body)
    for _ in range(3):
        s_next = re.sub(r"\\(?:textsc|text|textrm|textsf|texttt|emph|textbf|mbox)\{([^{}]*)\}", r"\1", s)
        if s_next == s:
            break
        s = s_next
    s = re.sub(r"\\xspace\b", "", s)
    return s.strip()


def _extract_preamble_macros(preamble: str) -> dict[str, str]:
    """Parse simple 0-arg \\newcommand/\\renewcommand/\\providecommand/\\def macros from preamble."""
    macros: dict[str, str] = {}
    new_cmd_pat = re.compile(r"\\(?:new|renew|provide)command\*?\s*")
    pos = 0
    while pos < len(preamble):
        m = new_cmd_pat.search(preamble, pos)
        if not m:
            break
        i = m.end()
        # Optional outer brace around {\Name} or bare \Name
        if i < len(preamble) and preamble[i] == "{":
            end_name = _find_matching_brace(preamble, i)
            if end_name < 0:
                pos = m.end()
                continue
            name_tok = preamble[i + 1 : end_name].strip()
            i = end_name + 1
        else:
            nm = re.match(r"\\[a-zA-Z@]+", preamble[i:])
            if not nm:
                pos = m.end()
                continue
            name_tok = nm.group(0)
            i += len(name_tok)
        while i < len(preamble) and preamble[i].isspace():
            i += 1
        # Skip parameterized macros like [1]
        if i < len(preamble) and preamble[i] == "[":
            pos = m.end()
            continue
        if i < len(preamble) and preamble[i] == "{":
            end_body = _find_matching_brace(preamble, i)
            if end_body > i:
                cmd_name = name_tok.lstrip("\\")
                if cmd_name and cmd_name not in _BUILTIN_TEX_COMMANDS and cmd_name not in _STRIP_CMD_SPECS:
                    cleaned = _clean_macro_body(preamble[i + 1 : end_body])
                    if cleaned and len(cleaned) <= 120:
                        macros[cmd_name] = cleaned
                pos = end_body + 1
                continue
        pos = m.end()

    def_pat = re.compile(r"\\def\\([a-zA-Z@]+)\s*")
    pos = 0
    while pos < len(preamble):
        m = def_pat.search(preamble, pos)
        if not m:
            break
        cmd_name = m.group(1)
        i = m.end()
        if i < len(preamble) and preamble[i] == "{":
            end_body = _find_matching_brace(preamble, i)
            if end_body > i and cmd_name not in _BUILTIN_TEX_COMMANDS and cmd_name not in _STRIP_CMD_SPECS:
                cleaned = _clean_macro_body(preamble[i + 1 : end_body])
                if cleaned and len(cleaned) <= 120:
                    macros[cmd_name] = cleaned
                pos = end_body + 1
                continue
        pos = m.end()
    return macros


def _expand_custom_macros(text: str, macros: dict[str, str]) -> str:
    if not macros:
        return text
    ordered = sorted(macros.keys(), key=len, reverse=True)
    pat = re.compile(r"\\(" + "|".join(re.escape(k) for k in ordered) + r")(?:\{\}|(?![a-zA-Z@]))")
    return pat.sub(lambda m: macros.get(m.group(1), m.group(0)), text)


def _strip_commands(text: str, specs: dict[str, int]) -> str:
    """Strip specified LaTeX commands along with their optional [...] and N balanced {...} arguments."""
    ordered = sorted(specs.keys(), key=len, reverse=True)
    pat = re.compile(r"\\(" + "|".join(re.escape(k) for k in ordered) + r")\*?(?![a-zA-Z@])")
    out: list[str] = []
    pos = 0
    n = len(text)
    while pos < n:
        m = pat.search(text, pos)
        if not m:
            out.append(text[pos:])
            break
        out.append(text[pos : m.start()])
        arity = specs[m.group(1)]
        idx = m.end()
        # Skip optional [...] arguments when arity > 0 or command is a declaration
        while True:
            j = idx
            while j < n and text[j].isspace():
                j += 1
            if j < n and text[j] == "[":
                b_end = _find_matching_bracket(text, j)
                if b_end >= 0:
                    idx = b_end + 1
                    continue
            break
        # Consume exact number of balanced {...} arguments
        for _ in range(arity):
            j = idx
            while j < n and text[j].isspace():
                j += 1
            if j < n and text[j] == "{":
                c_end = _find_matching_brace(text, j)
                if c_end >= 0:
                    idx = c_end + 1
                    continue
            break
        # Consume optional trailing empty {} (e.g. \icmlEqualContribution{})
        j = idx
        while j < n and text[j].isspace():
            j += 1
        if arity == 0 and j + 1 < n and text[j : j + 2] == "{}":
            idx = j + 2
        pos = idx
    return "".join(out)


def _unwrap_twocolumn(text: str) -> str:
    """Unwrap \\twocolumn[...] wrapper brackets cleanly while keeping inner content."""
    pat = re.compile(r"\\twocolumn\*?(?![a-zA-Z@])")
    out: list[str] = []
    pos = 0
    n = len(text)
    while pos < n:
        m = pat.search(text, pos)
        if not m:
            out.append(text[pos:])
            break
        out.append(text[pos : m.start()])
        i = m.end()
        while i < n and text[i].isspace():
            i += 1
        if i < n and text[i] == "[":
            b_end = _find_matching_bracket(text, i)
            if b_end >= 0:
                out.append("\n\n" + text[i + 1 : b_end] + "\n\n")
                pos = b_end + 1
                continue
        pos = m.end()
    return "".join(out)


def _clean_tex_inline(text: str) -> str:
    s = _resolve_texorpdfstring(text)
    s = re.sub(r"\\(?:textbf|textit|emph|underline|texttt|textrm)\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\label\{[^}]*\}", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _is_noise_block(blk: str) -> bool:
    """Return True if a candidate paragraph block contains only TeX setup boilerplate or bare brackets."""
    s = blk.strip()
    if not s:
        return True
    if re.fullmatch(r"[\[\]{}().,;:\s]+", s):
        return True
    if s.startswith("\\") and not re.match(r"^\\(?:textbf|textit|emph|texttt|textsc|cite|ref|eqref|autoref|cref)\b", s):
        # Strip \cmd[...]{...} tokens and check whether real prose remains
        stripped_cmds = re.sub(r"\\[a-zA-Z@]+\*?(?:\[[^\]]*\])?(?:\{[^{}]*\})*", " ", s)
        stripped_cmds = re.sub(r"[\[\]{}().,;:\s]", "", stripped_cmds)
        if len(stripped_cmds) < 3:
            return True
    return False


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

    b_m = _DOC_BEGIN_RE.search(stripped)
    e_m = _DOC_END_RE.search(stripped, b_m.end() if b_m else 0)
    preamble = stripped[: b_m.start()] if b_m else ""
    body = stripped[(b_m.end() if b_m else 0) : (e_m.start() if e_m else len(stripped))]
    custom_macros = _extract_preamble_macros(preamble)

    segments: list[dict] = []
    idx = 0

    def _add(kind: str, en_text: str, section: str, zone: str, level: int = 0) -> None:
        nonlocal idx
        expanded = _expand_custom_macros(en_text, custom_macros)
        clean = _clean_tex_inline(expanded)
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

    raw_title = _extract_cmd_arg(stripped, ("title", "icmltitle"))
    if raw_title:
        title_clean = re.sub(r"\\\\+", " ", _resolve_texorpdfstring(raw_title))
        _add("title", title_clean, section="Title", zone="main", level=0)

    abs_m = _ABSTRACT_RE.search(body)
    if abs_m:
        for para in _split_blocks(abs_m.group(1)):
            if not _is_noise_block(para):
                _add("abstract", para, section="Abstract", zone="main", level=1)
        body = body[: abs_m.start()] + "\n\n" + body[abs_m.end() :]

    # Strip non-prose template/external-reference environments
    for env_name in _NON_PROSE_ENVS:
        body = re.sub(
            rf"\\begin\{{{re.escape(env_name)}\}}[\s\S]*?\\end\{{{re.escape(env_name)}\}}",
            "\n\n",
            body,
        )

    # Unwrap \twocolumn[...] before stripping front-matter metadata macros
    body = _unwrap_twocolumn(body)

    # Replace float blocks (figure/table/algorithm) with balanced-brace caption markers
    def _float_repl(match: re.Match[str]) -> str:
        env = match.group(1).rstrip("*")
        inner = match.group(2)
        cap_raw = _extract_cmd_arg(inner, ("caption",))
        if cap_raw:
            cap_clean = _clean_tex_inline(_expand_custom_macros(cap_raw, custom_macros))
            if cap_clean:
                return f"\n\n[{env.title()} Caption] {cap_clean}\n\n"
        return "\n\n"

    body = _FLOAT_BLOCK_RE.sub(_float_repl, body)
    body = _strip_commands(body, _STRIP_CMD_SPECS)
    body = re.sub(r"\\(?:vskip|hskip|kern)\s*[-+]?[\d.]+\s*(?:in|pt|em|ex|cm|mm|bp|sp|pc)\b", " ", body)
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
            heading_txt = _clean_tex_inline(_expand_custom_macros(hm.group(2), custom_macros))
            if heading_txt:
                current_section = heading_txt
                _add("heading", heading_txt, section=current_section, zone=zone, level=level_map.get(cmd, 2))
            continue
        if blk.startswith("\\bibliography") or blk.startswith("\\bibliographystyle") or blk.startswith("\\begin{thebibliography}"):
            break
        if _is_noise_block(blk):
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
