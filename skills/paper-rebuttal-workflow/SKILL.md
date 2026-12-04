---
name: paper-rebuttal-workflow
description: Decompose peer-review comments into atomic Todo items, ground revision plans in feasible evidence, anchor manuscript edits to latexdiff hunks, audit response traceability, and draft point-to-point rebuttal letters or venue-transfer plans.
license: MIT
metadata:
  author: CleckToStart
  version: "1.0.0"
  repository: "https://github.com/CleckToStart/Rebuttal-Sidecar"
---

# paper-rebuttal-workflow

Run an auditable, stress-free peer-review revision cycle: split messy reviewer paragraphs into atomic items, map every edit to concrete manuscript changes, and deliver a calm, evidence-backed response letter (or clean venue-transfer plan).

> **Language mandate (简体中文)**: All user-facing deliverables — reviewer comment decomposition tables, `.rebuttal_todo.json` `summary` / revision notes, transfer plans, and `docs/todo.md` updates — **MUST be written in Simplified Chinese** (`简体中文`). Formal point-to-point response letters (`response_draft` / `export_rebuttal_letter`) match the submission venue language (typically English for international conferences/journals, Chinese for Chinese journals).

## When to Use

- Receiving Major/Minor Revision or Revise-and-Resubmit reviewer reports
- Decomposing reviewer comments into `.rebuttal_todo.json` (or a Markdown revision ledger) with exact manuscript locations
- Auditing whether every promised revision actually exists in the manuscript diff (`diff.tex` / `latexdiff`)
- Writing point-to-point Markdown or LaTeX rebuttal letters, or planning a resubmission transfer after rejection

## Workflow Steps

### 1. Atomic Comment Decomposition & Triage

Never treat a multi-part reviewer paragraph as a single checkbox. Split every report into atomic IDs (`R1-C1`, `R1-C2`, `R2-C1`, ...):

- Classify each item by **priority (`Major / Minor / Clarification`)** and **action type (`New Experiment / Analysis & Discussion / Text Clarification / Correction / Polite Boundary`)**.
- Search the manuscript `.tex` source to anchor every item to an exact **`target_location`** (section, file, paragraph, equation, or table — e.g., `Section 3.2, Eq. (4)`).
- Surface cross-reviewer conflicts early (e.g., R1 wants deeper derivation while R2 wants shorter exposition) and propose a balanced resolution.

### 2. Evidence-Grounded Revision Policy

- **Promise only what can be verified**: Never promise unexecuted experiments, fabricated metrics, or future results inside a rebuttal letter.
- **No defensive escalation**: Acknowledge valid gaps directly, lead with the concrete fix or empirical finding, and quote the exact modified location so reviewers do not have to hunt.
- **Keep ledger synced**: Update `docs/claims_ledger.md` and `docs/todo.md` whenever revision experiments add new results or narrow claims.

## Handling Appendix-Heavy / AI-Assisted Review Criticisms

Peer reviews increasingly include LLM-assisted weaknesses drawn from deep in the appendix (implementation/notation mismatches, requests for extra statistical tests on secondary tables, or peripheral confounds). Apply a **Fix-and-Recenter** strategy:

1. **Tag Each Weakness by Scope**:
   - Classify every reviewer comment as `Core-Contribution` (`[Main]` — framing, core method, primary empirical claims) or `Appendix-Detail` (`[Appendix]` — supplementary tables, deep-appendix proofs, or minor statistical requests).
2. **Fix Fast to Neutralize "Unpolished" Impressions**:
   - For valid `Appendix-Detail` catches (e.g., symbolic vs. hardcoded hyperparameter mismatch, missing seed variance/CI, unclear secondary ablation setup), patch them cleanly in the revision and acknowledge concisely without over-apologizing.
3. **Recenter the Narrative**:
   - Prevent the rebuttal from derailing into endless peripheral experiments. After addressing concrete appendix details, explicitly connect the response back to why the main body's core contribution and primary conclusions remain intact.

### 3. Diff-Linkage & Traceability Audit

Before finalizing any rebuttal package, audit bidirectional traceability between **Revisions** and **Response Claims**:

- **Zero unlinked claims**: Every Todo marked revised must cite the concrete change (`latexdiff` Hunk IDs `H1, H2, ...` when available, or explicit old→new diff summary).
- **Zero silent major edits**: Any substantial `diff` block in the revised manuscript should belong to at least one tracked reviewer Todo (or an explicitly documented author cleanup) rather than unexplained churn.
- Check that no new numbers disagree with `datas/README.md` or `docs/claims_ledger.md`.

### 4. Point-to-Point Response Letter & Rejection Transfer

- **Response Letter (Markdown & LaTeX)**: Organize cleanly by Reviewer, quoting concise comment summaries, stating the direct action taken, linking exact manuscript locations/diff anchors, and properly escaping LaTeX special characters (`_`, `%`, `&`, `#`, `$`).
- **Venue Transfer after Rejection**: Create a fresh submission folder under `docs/manuscripts/<NewJournal>_manuscript/` (or `<Journal>_manuscript_r2/`), keep the old submitted baseline cleanly preserved in Git tag/`_archive/`, and carry unresolved reviewer objections into the new draft's checklist so you never resubmit unfixed flaws.

## Optional Rebuttal-Sidecar MCP Acceleration

This skill runs **100% standalone** via `.rebuttal_todo.json`, `git diff` / `latexdiff`, and Markdown/LaTeX files. When `rebuttal-sidecar` MCP is connected, you unlock full native desktop synchronization:

1. Inspect state with `list_paper_manuscripts` and `list_review_todos(include_hunks=true)`.
2. Sync atomic items via `upsert_review_todo` / `delete_review_todo`, tagging each summary/draft clearly with `[Main]` (`Core-Contribution`) or `[Appendix]` (`Appendix-Detail`).
3. **Auto-link multi-hunk manuscript edits immediately after editing `.tex` files**: call `link_review_diff_hunks(refresh_diff=true, todo_id="R1-C1", auto_link_orphans=true, status="agent_done")` for a single-comment pass, or `link_review_diff_hunks(refresh_diff=true, links=[...])` for multi-comment edits so every modified section hunk (`H1, H2, ...`) binds directly to its reviewer Todo(s).
4. Run sandboxed compilation (`trigger_latex_compile`) so Diff PDF, Clean PDF, and `[R1-C1]` margin-tagged marked manuscript stay cleanly updated without touching repo files.
5. Generate linked Markdown/LaTeX point-to-point letters via `export_rebuttal_letter(include_diff_refs=true)` and sync overarching takeaways to `save_research_doc`.
