# Rebuttal Sidecar Agent Skills

This directory packages a modular, open-standard ([Agent Skills](https://agentskills.io/)) **academic paper full-lifecycle skill suite**. Each skill is **dual-mode**: it runs **100% standalone** on plain files + Git in any coding agent, and automatically leverages **Rebuttal Sidecar** + MCP acceleration when connected.

> **Scope note**: By design, this suite focuses on research ideation, documentation, literature & evidence, experiment ledgers, scientific writing/polishing, rigorous review/integrity checks, and peer-review rebuttal workflows — **plotting and figure-drawing skills are intentionally excluded** so you can pair any dedicated plotting tool you prefer.
>
> **Chinese Reading Copies (中文阅读版，仅供用户自行阅读)**: Simplified Chinese reading translations of all 7 skills live under [`docs/skills-zh/`](../docs/skills-zh/README.md) (intentionally excluded from the software installer/binary and `npx skills` imports).
>
> **Language Policy (面向用户文档强制中文规范)**: All user-facing documents (`docs/master_design.md` 课题主文档, `docs/claims_ledger.md` 证据台账, `docs/todo.md` 待办事项与预算排期, `datas/README.md` 数据溯源说明, experiment logs, literature reviews, simulated review reports, rebuttal decomposition plans, and interactive summaries) **MUST be written in Simplified Chinese (简体中文)** following the standard Chinese templates under [`research-docs-workflow/assets/`](research-docs-workflow/assets/). Only English-venue manuscript LaTeX sources (`*.tex`), formal English companions (`highlights.tex`, `cover_letter.tex`), and final response letters sent to English-venue reviewers use English.

---

## Full Paper Lifecycle Suite (7 Skills)

| Stage | Skill | Focus & Distilled Principles |
| :--- | :--- | :--- |
| **0. Repo & Docs Foundation** | [`research-docs-workflow`](research-docs-workflow/SKILL.md) | Three Core Docs (`master_design.md` / `claims_ledger.md` / `todo.md`), per-submission flat `docs/manuscripts/<JournalAbbr>_manuscript/` isolation, `latex_templates/` + `figure_edit/*.pptx` `.gitignore`, `datas/README.md`, and standalone `docs:` commits. |
| **1. Ideation & Intuition** | [`research-idea-and-intuition`](research-idea-and-intuition/SKILL.md) | Socratic problem narrowing, 5-Dimension Value Framework (*Higher / Faster / Stronger / Cheaper / Broader*), MECE & 3-minute reviewer sharpness test, concept-only gate, and human-owned Vibe Research taste. |
| **2. Literature & Evidence** | [`literature-and-evidence`](literature-and-evidence/SKILL.md) | Cluster-based prior-art gap analysis, dated preprint overlap monitoring, explicit study-screening boundary, and zero-hallucination BibTeX verification. |
| **3. Experiments & Ledger** | [`experiment-and-ledger`](experiment-and-ledger/SKILL.md) | Claim-mapped benchmarks & ablations, strict *Proposed / Executed / Verified* state separation, negative-finding preservation, `datas/README.md` lineage, and post-round `claims_ledger.md` + `todo.md` closure. |
| **4. Writing & Humanization** | [`academic-paper-writing`](academic-paper-writing/SKILL.md) | 4-beat Abstract, Hourglass / 7-element Introduction logic, evidence-first Results narrative, tiered section jargon budget & anti-noun-stacking, anti-AI-tell guardrails, self-contained main body, symbol/cross-ref consistency hygiene, and companions (`title_page.tex`, `highlights.tex` ≤ 85 chars, `cover_letter.tex`). |
| **5. Review & Integrity** | [`paper-review-and-integrity`](paper-review-and-integrity/SKILL.md) | Dual-track pre-submission AI review (P0 Main-Body Human Proxy vs. P1 Full-Paper Consistency Auditor), first-3-minute test, numerical/claim cross-audit against `claims_ledger.md` & `datas/README.md`, citation audit, double-blind anonymity check, and pre-submission gates. |
| **6. Peer-Review Rebuttal** | [`paper-rebuttal-workflow`](paper-rebuttal-workflow/SKILL.md) | Atomic comment decomposition (`R1-C1`), `[Main]` vs. `[Appendix]` Fix-and-Recenter strategy, evidence-grounded promises, bidirectional `latexdiff` hunk-linkage audit, escaped LaTeX/Markdown response letters, and clean rejection/venue-transfer plans. |

---

## Dual-Mode Skill Design Standard (Authoring Guide for New Skills)

All skills in this repository follow two rules so standalone CLI users and Rebuttal Sidecar desktop users share one clean contract:

1. **Filesystem-as-Contract (Standalone First)**: Every workflow reads and writes plain human-readable Markdown / JSON / `.tex` / `.bib` / Git history (`docs/`, `<JournalAbbr>_manuscript/`, `.rebuttal_todo.json`). Zero proprietary lock-in or required daemon.
2. **Optional Rebuttal-Sidecar MCP Acceleration**: Place a dedicated section at the bottom of `SKILL.md` naming relevant MCP tools (`read_research_doc`, `save_research_doc`, `list_paper_manuscripts`, `list_review_todos`, `upsert_review_todo`, `trigger_latex_compile`, `export_rebuttal_letter`) as optional speedups when the MCP server is online.

---

## How to Import

### Option A: One-Command Install (`npx skills`)

```bash
npx skills add CleckToStart/Rebuttal-Sidecar
```

### Option B: Manual Copy to Your Agent's Skills Directory

Copy the desired skill folders (or all subdirectories under `skills/`) into your agent's skill directory:

| AI Agent / IDE | Project-Level Path | User-Global Path |
| :--- | :--- | :--- |
| **Claude Code** | `.claude/skills/<skill-name>/` | `~/.claude/skills/<skill-name>/` |
| **OpenAI Codex** | `.agents/skills/<skill-name>/` | `~/.agents/skills/<skill-name>/` |
| **Cursor** | `.cursor/skills/<skill-name>/` | `~/.cursor/skills/<skill-name>/` |
| **Antigravity / Gemini CLI** | `.gemini/antigravity/skills/<skill-name>/` | `~/.gemini/antigravity/skills/<skill-name>/` |

Example (PowerShell — install all 7 skills globally for Claude Code):

```powershell
Get-ChildItem -Directory ".\skills" | ForEach-Object {
    Copy-Item -Recurse -Force $_.FullName "$HOME\.claude\skills\$($_.Name)"
}
```
