<div align="center">

<img src="assets/icon.png" width="84" height="84" alt="Rebuttal Sidecar Logo" />

# Rebuttal Sidecar

**A Lightweight Local AI-Collaborative Desktop Workbench for the Full Lifecycle of Academic Paper Revisions and Patent Disclosures**

[![Release](https://img.shields.io/badge/release-v1.2.0-4f46e5?style=flat-square)](https://github.com/CleckToStart/Rebuttal-Sidecar/releases)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011%20(x64)-0ea5e9?style=flat-square)](https://github.com/CleckToStart/Rebuttal-Sidecar/releases)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![MCP](https://img.shields.io/badge/MCP-Streamable%20HTTP%20%26%20Stdio-10b981?style=flat-square)](#-mcp--ai-agent-collaboration)
[![Build](https://img.shields.io/badge/build-Nuitka%20%2B%20Inno%20Setup-f59e0b?style=flat-square)](build_nuitka.ps1)
[![License](https://img.shields.io/badge/license-MIT-64748b?style=flat-square)](LICENSE)

[简体中文](README.md) | **English**

[Core Features](#-core-features) ·
[Quick Start](#-quick-start) ·
[MCP & AI Collaboration](#-mcp--ai-agent-collaboration) ·
[Built-in Agent Skills](#-built-in-agent-skills-7-skill-paper-lifecycle-suite) ·
[Architecture](#-architecture) ·
[CLI & Packaging](#-cli-arguments--packaging) ·
[License](#-license)

</div>

---

## Why Rebuttal Sidecar?

During major revisions for top conferences/journals and Chinese patent disclosure drafting, researchers constantly switch between code editors, LaTeX CLIs, Word track changes, archived drafts, and AI coding assistants. **Rebuttal Sidecar** acts as a dedicated local desktop companion ("Sidecar")—completely decoupled from your choice of AI client and never polluting your manuscript repository—delivering out-of-the-box visual review, version provenance, and AI-assisted closed loops.

| Traditional Pain Point | Rebuttal Sidecar Solution |
| :--- | :--- |
| `latexdiff` and build artifacts (`.aux` / `.log` / `diff.tex`) clutter the Git workspace | All flattening, diffing, and LaTeX compilation run strictly inside an isolated `%TEMP%/rebuttal_sidecar/` sandbox |
| Renaming folders or splitting `.tex` files breaks lookup against submitted Git baselines | Read-only extraction from Git tags/branches/commits or `_archive`, resolving cross-directory moves and `\input` trees automatically |
| Markdown ↔ Word round-trips for patent disclosures lose attorney redlines and comments | One-click standard `.docx` export and native parsing of Word Track Changes & anchored comments |
| Patent annuity and OA deadlines slip easily; naive polling timers drift after laptop sleep | Persists absolute UTC deadlines synced with Win32 `WM_POWERBROADCAST` wake recalibration and native notifications |
| Every IDE / CLI Agent launches duplicate Python backends and file watchers | Supports both **Streamable HTTP** and **Stdio proxy reuse** MCP Server, plus an integrated ConPTY terminal drawer |

---

## Core Features

### 1. Paper Lifecycle Workbench

- **Flexible Workspace Discovery & Three Core Docs**: Works seamlessly with `docs/manuscripts/`, `docs/manuscript/`, `manuscripts/`, `papers/`, or direct single-manuscript folders; excludes `latex_templates/` automatically and monitors/edits the `docs/` Three Core Docs (`master_design.md` / `claims_ledger.md` / `todo.md`).
- **Zero-Pollution Sandboxed Compilation**: Automatically flattens nested `\input` / `\include` trees, strips comments cleanly, hydrates persistent caches, and writes zero temporary build files into your source repo.
- **Multi-View PDF, MCP Bilingual Comparison & Insights Dashboard**: Lazy-loaded **PDF.js** viewer offering `Diff`, `Clean`, `Split Compare`, and an **EN–ZH Bilingual View** powered by MCP Agent translation (with KaTeX rendering and stale-segment highlighting), plus a **Paper Insights** workbench with 6-dimension pre-submission checks, claim provenance matrix, appendix-bias distribution radar, and 3-column revision lens.
- **Cross-Refactor Git & Archive Baselines**: Compare against any Git commit, tag, branch, or local `_archive` folder even after directories are reorganized or `.tex` files split.
- **Review Todo Kanban**: Atomic `.rebuttal_todo.json` storage with per-reviewer and status (`pending` / `agent_done` / `confirmed`) filters, multi-hunk `latexdiff` linkage, and one-click Markdown/LaTeX point-to-point rebuttal letter export.
- **Submission Companions & Configurable Toolchain**: Auto-detects `Title Page`, `Highlights` (with ≤ 85-character line check), `Cover Letter`, and `Declaration`; keeps auto-compile off by default and provides MiKTeX / TeX Live environment diagnostics.

### 2. Patent Lifecycle Workbench

- **Markdown ↔ Word Bidirectional Loop**: Draft technical disclosures in `disclosure.md` alongside AI, export properly structured Chinese `.docx` disclosures, and import attorney-returned `.docx` redlines and comments with full context.
- **Transparent Local Snapshots & Symmetric Diff**: Zero-friction Git-backed snapshot engine (`v1-交底初稿`, `v2-代理返回`, etc.) with card-based `Baseline A ⇄ Target B` cross-format (`.md` / `.docx`) paragraph diffing and one-click swap.
- **Attorney / OA Ambiguous Feedback Decomposition**: Capture raw attorney/examiner feedback, break it into structured action plans, clarification questions, and reply drafts, and export Markdown/Word confirmation sheets.
- **Figures, Reference Numerals & Tables Workbench**: Manage `figures/` assets, track citation coverage, insert section-anchored figure references, audit numeral consistency (`101`, `102`, ...), and edit structured comparison tables exported cleanly to Word.
- **CNIPA Lifecycle & Global Reminder Scheduler**: Calculates statutory annual fees (Invention 20y / Utility Model 10y / Design 15y with 0% / 70% / 85% fee reduction), custom OA deadlines, per-patent mute switches, Windows scheduled tasks, and optional SMTP email alerts.

### 3. MCP & AI Agent Collaboration

Rebuttal Sidecar exposes an **Agent-Agnostic** standard MCP Server. Click **🔌 MCP** in the top bar for live endpoints and copy-paste client snippets for Claude Code, Codex, Cursor, Gemini CLI, or Antigravity:

```json
{
  "mcpServers": {
    "rebuttal-sidecar": {
      "command": "C:\\Users\\<you>\\AppData\\Local\\Programs\\RebuttalSidecar\\RebuttalSidecar.exe",
      "args": ["--mcp"]
    }
  }
}
```

> [!TIP]
> When the desktop app is already running, `--mcp` automatically proxies to the live desktop HTTP `/mcp` endpoint (preventing duplicate watchers or state conflicts). When the desktop app is closed, `--mcp` seamlessly runs in lightweight standalone mode.

<details>
<summary>View all 23 built-in MCP tools</summary>

| Tool Name | Workbench | Description |
| :--- | :---: | :--- |
| `get_sidecar_status` | Global | Inspect active workspace, manuscript, patent directory, compiler, and reminder state |
| `list_projects` | Global | List recent paper workspaces and patent projects (pinned state, stage, reminders) |
| `open_project` | Global | Open, initialize, or switch the active paper workspace or patent project |
| `list_paper_manuscripts` | Paper | List discovered manuscripts, companion files, and Git/`_archive` baselines |
| `read_research_doc` | Paper | Read the Three Core Docs (`master_design.md` / `claims_ledger.md` / `todo.md`) |
| `save_research_doc` | Paper | Atomically write or template-initialize core research docs and refresh UI |
| `get_bilingual_segments` | Paper | Extract structured English LaTeX segments (with hashes and stale status) for translation |
| `save_bilingual_translation` | Paper | Save Chinese translations, generate `<entry>_zh.md`, and refresh bilingual view |
| `audit_paper_insights` | Paper | Layer-1 static screening queue (main/appendix params, table stats, AI tells, ledger alignment) for AI verification |
| `resolve_insight_finding` | Paper | Dismiss verified static false positives or restore findings into the active AI audit queue |
| `list_review_todos` | Paper | List `.rebuttal_todo.json` items filtered by reviewer or status (optionally with diff hunks) |
| `upsert_review_todo` | Paper | Create or update review Todo items, locations, and response drafts |
| `delete_review_todo` | Paper | Delete a review Todo item by ID |
| `link_review_diff_hunks` | Paper | Link one or multiple `latexdiff` hunks (`H1`, `H2`, ...) to reviewer Todo IDs |
| `export_rebuttal_letter` | Paper | Export Markdown or properly escaped LaTeX point-to-point rebuttal letters |
| `trigger_latex_compile` | Paper | Trigger sandboxed `latexdiff` and Clean/Diff/Marked PDF compilation |
| `get_patent_overview` | Patent | Retrieve patent metadata, document list, numeral audit, snapshots, and fee alerts |
| `read_patent_document` | Patent | Read Working Tree or snapshot `.md`/`.docx` contents and attorney comments |
| `save_patent_markdown` | Patent | Atomically write or patch `disclosure.md` and notify UI |
| `diff_patent_documents` | Patent | Compare two patent versions across `.md` and `.docx` at paragraph granularity |
| `patent_feedback_manage` | Patent | Manage raw attorney/OA feedback, decomposed cards, and confirmation exports |
| `patent_check_numerals` | Patent | Audit figure numeral consistency across disclosure prose and exports |
| `patent_snapshot_and_export` | Patent | List/create tagged snapshots or export formatted Word `.docx` disclosures |

</details>

---

## Built-in Agent Skills (7-Skill Paper Lifecycle Suite)

This repository includes **7 full-lifecycle research skills** following the open [Agent Skills](https://agentskills.io/) specification (see [`skills/README.md`](skills/README.md); Simplified Chinese human-reading versions are available in [`docs/skills-zh/`](docs/skills-zh/README.md) and are excluded from software packaging). Every skill is **dual-mode**: it runs **100% standalone** on plain Markdown/LaTeX/Git and automatically uses `rebuttal-sidecar` MCP tools when connected (plotting/figure drawing is intentionally excluded):

| Stage | Skill | Chinese Reading Doc | Core Focus & Principles |
| :--- | :--- | :---: | :--- |
| **0. Docs Foundation** | [`research-docs-workflow`](skills/research-docs-workflow/SKILL.md) | [中文](docs/skills-zh/research-docs-workflow.md) | Three Core Docs under `docs/`, per-venue flat manuscript folders, `latex_templates/` + `.pptx` gitignore, standalone `docs:` commits |
| **1. Ideation & Intuition** | [`research-idea-and-intuition`](skills/research-idea-and-intuition/SKILL.md) | [中文](docs/skills-zh/research-idea-and-intuition.md) | Socratic problem narrowing, 5-Dimension Value Framework, MECE + 3-minute reviewer test, concept-only gate |
| **2. Literature & Evidence** | [`literature-and-evidence`](skills/literature-and-evidence/SKILL.md) | [中文](docs/skills-zh/literature-and-evidence.md) | Mechanism-clustered comparison matrices, dated preprint tracking, explicit study-screening boundary, zero-hallucination BibTeX |
| **3. Experiments & Ledger** | [`experiment-and-ledger`](skills/experiment-and-ledger/SKILL.md) | [中文](docs/skills-zh/experiment-and-ledger.md) | Claim-mapped ablations, *Proposed / Executed / Verified* state discipline, `datas/README.md` lineage, closed-loop updates |
| **4. Writing & Humanization** | [`academic-paper-writing`](skills/academic-paper-writing/SKILL.md) | [中文](docs/skills-zh/academic-paper-writing.md) | 4-beat Abstract, Hourglass Intro, tiered section jargon budget & anti-noun-stacking, anti-AI-tell guardrails, main-appendix & symbol consistency |
| **5. Review & Integrity** | [`paper-review-and-integrity`](skills/paper-review-and-integrity/SKILL.md) | [中文](docs/skills-zh/paper-review-and-integrity.md) | Dual-track pre-submission audit (P0 Main-Body Human Proxy vs. P1 Full-Paper Technical Auditor), multi-surface number/citation/blind checks |
| **6. Peer-Review Rebuttal** | [`paper-rebuttal-workflow`](skills/paper-rebuttal-workflow/SKILL.md) | [中文](docs/skills-zh/paper-rebuttal-workflow.md) | Atomic `R1-C1` decomposition, `[Main]`/`[Appendix]` Fix-and-Recenter strategy, bidirectional hunk linkage, escaped letters & transfer plans |

### Import into Your AI Coding Agent

```bash
# Install all 7 skills via Agent Skills CLI
npx skills add CleckToStart/Rebuttal-Sidecar
```

Or copy subdirectories under `skills/` into `.claude/skills/`, `.agents/skills/`, `.cursor/skills/`, or `.gemini/antigravity/skills/`.

---

## Quick Start

### Option A: Windows Installer (Recommended)

Download `RebuttalSidecar-Setup-1.2.0.exe` from [GitHub Releases](https://github.com/CleckToStart/Rebuttal-Sidecar/releases):

- Built with Nuitka `--standalone` + Simplified Chinese Inno Setup 6 wizard; supports per-user installation without admin privileges, modular component selection (**Full / Paper Only / Patent Only**), version-aware upgrade detection, optional auto-start on boot (off by default via pure `winreg`), and zero-config demo workspaces.

### Option B: Run from Source

Requires Windows 10 / 11 (x64), Python 3.10+ (3.12 recommended), and optional MiKTeX / TeX Live + Git.

```powershell
git clone https://github.com/CleckToStart/Rebuttal-Sidecar.git
cd "Rebuttal Sidecar"

python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"

# Launch desktop app
.venv\Scripts\python.exe src\main.py "E:\path\to\your\paper_or_repo"

# Or headless HTTP/SSE server
.venv\Scripts\python.exe src\main.py --headless --port 8765
```

---

## Architecture

```mermaid
flowchart LR
    subgraph UI["Desktop & Frontend (PyWebView2 + Alpine.js)"]
        WB["Dual Workbench UI<br/>(Paper Rebuttal / Patent)"]
        PDF["PDF.js Worker<br/>(Lazy Loaded / Idle Disposed)"]
        TERM_UI["xterm.js Drawer<br/>(Dynamic Load / Idle Release)"]
    end

    subgraph Core["Local Daemon Core (src/server.py)"]
        HTTP["Bottle ThreadingWSGI + SSE Broker"]
        LIFE["Idle Hibernation<br/>(SSE & Visibility Memory GC)"]
        DIFF_POOL["Diff Worker Pool"]
        MCP["MCP Server<br/>(/mcp HTTP & --mcp Stdio Proxy)"]
        PTY["ConPTY Manager<br/>(Pure Python Win32 PTY)"]
    end

    subgraph Engine["Engines & Windows Hardening"]
        TEX["Sandboxed LaTeX Engine<br/>(diff_engine / watcher)"]
        PAT["Patent Engine<br/>(docx_engine / patent_vcs)"]
        WIN32["Win32 System Layer<br/>(Job Object / Mutex / WM_POWERBROADCAST / Shell_NotifyIconW)"]
    end

    UI <-->|"HTTP / SSE"| HTTP
    PDF <-->|"PDF Stream"| HTTP
    TERM_UI <-->|"ConPTY Stream"| PTY
    HTTP --> LIFE
    HTTP --> DIFF_POOL
    HTTP --> MCP
    DIFF_POOL --> TEX
    DIFF_POOL --> PAT
    TEX --> WIN32
    PTY --> WIN32
```

---

## CLI Arguments & Packaging

### CLI Flags (`src/main.py`)

| Flag | Description |
| :--- | :--- |
| `workspace` | Optional positional argument to open a paper repo on startup |
| `--headless` | Run local HTTP/SSE and scheduler backend without opening a GUI window |
| `--port <N>` | Bind a specific local port (default `0` picks an ephemeral port) |
| `--mcp` | Run standard MCP over Stdio JSON-RPC (auto-proxies to running desktop instance) |
| `--standalone` | With `--mcp`, force standalone mode without proxying to desktop |
| `--connect-url <URL>` | With `--mcp`, explicitly target an HTTP `/mcp` URL |
| `--check-reminders` | Run one patent reminder check and exit |
| `--allow-multi` | Bypass single-instance mutex to allow multiple desktop windows |
| `--modules <list>` | Override active modules (`paper`, `patent`, or `paper,patent`) |

### Repository Layout

```text
Rebuttal Sidecar/
├── src/                        # Python backend & Win32 desktop shell
├── web/                        # Zero-build frontend (Alpine.js + KaTeX + lazy PDF.js / xterm.js)
├── skills/                     # Open-standard Agent Skills (packaged + npx skills compatible)
├── docs/skills-zh/             # Simplified Chinese human-reading docs for the 7 skills (unpackaged)
├── installer/                  # Inno Setup 6 Chinese wizard & upgrade script
├── tests/                      # End-to-end Pytest suite (67 tests)
├── build_nuitka.ps1            # One-command Nuitka + Inno Setup 6 builder
├── README.md                   # Default Simplified Chinese README
├── README_EN.md                # English README
└── pyproject.toml              # Project metadata & dependencies
```

### Tests & Build Commands

```powershell
# Run full automated test suite
.venv\Scripts\python.exe -m pytest -v

# Build standalone Nuitka distribution
powershell -ExecutionPolicy Bypass -File .\build_nuitka.ps1

# Build standalone + Inno Setup 6 Windows Installer
powershell -ExecutionPolicy Bypass -File .\build_nuitka.ps1 -Installer
```

---

## License

Licensed under the [MIT License](LICENSE).
