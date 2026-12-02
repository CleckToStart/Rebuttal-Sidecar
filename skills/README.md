# Rebuttal Sidecar Agent Skills

This directory packages reusable, open-standard [Agent Skills](https://agentskills.io/) designed to pair with **Rebuttal Sidecar** for academic research documentation, multi-submission manuscript management, and peer-review rebuttal workflows.

## Available Skills

| Skill | Purpose |
| :--- | :--- |
| [`research-docs-workflow`](research-docs-workflow/SKILL.md) | Standardize `docs/` using the Three Core Documents (`master_design.md`, `claims_ledger.md`, `todo.md`), per-submission flat LaTeX folders (`docs/manuscripts/<JournalAbbr>_manuscript/`), `.gitignore` rules for templates/PPTX/builds, and clean standalone Git doc commits. |

## How to Import

Each skill folder contains a valid `SKILL.md` (YAML frontmatter + Markdown instructions) plus starter templates under `assets/`, making it directly importable across major AI coding assistants:

### Option A: One-Command Install (`npx skills`)

```bash
npx skills add CleckToStart/Rebuttal-Sidecar
```

### Option B: Manual Copy to Your Agent's Skills Directory

Copy `skills/research-docs-workflow/` into the corresponding skill directory (project-local or user-global):

| AI Agent / IDE | Project-Level Path | User-Global Path |
| :--- | :--- | :--- |
| **Claude Code** | `.claude/skills/research-docs-workflow/` | `~/.claude/skills/research-docs-workflow/` |
| **OpenAI Codex** | `.agents/skills/research-docs-workflow/` | `~/.agents/skills/research-docs-workflow/` |
| **Cursor** | `.cursor/skills/research-docs-workflow/` | `~/.cursor/skills/research-docs-workflow/` |
| **Antigravity / Gemini CLI** | `.gemini/antigravity/skills/research-docs-workflow/` | `~/.gemini/antigravity/skills/research-docs-workflow/` |

Example (PowerShell):

```powershell
Copy-Item -Recurse -Force ".\skills\research-docs-workflow" "$HOME\.claude\skills\research-docs-workflow"
```
