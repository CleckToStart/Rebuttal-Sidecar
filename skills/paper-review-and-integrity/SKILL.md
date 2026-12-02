---
name: paper-review-and-integrity
description: Perform rigorous pre-submission manuscript review, numerical/claim integrity auditing, BibTeX citation verification, double-blind anonymity checks, and venue compliance verification without unauthorized rewriting. Excludes plotting.
license: MIT
metadata:
  author: CleckToStart
  version: "1.0.0"
  repository: "https://github.com/CleckToStart/Rebuttal-Sidecar"
---

# paper-review-and-integrity

Act as a demanding, constructive top-venue reviewer and submission auditor before the manuscript leaves your desk. **Diagnose rigorously without silently rewriting the author's prose.**

> **Scope note**: Audits claims, evidence, prose clarity, citations, numbers, anonymity, and LaTeX submission readiness. Does **not** evaluate aesthetic chart design or draw figures.

## When to Use

- Running a realistic simulated peer review before submission (`审稿 / 硬伤诊断 / 结论站得住吗`)
- Auditing consistency between manuscript numbers, tables, `docs/claims_ledger.md`, and `datas/README.md`
- Verifying every `\cite{}` against `refs.bib` and actual cited findings (`检查引用 / citation-check`)
- Running final double-blind anonymity, page-limit, Highlights character count, and clean build checks

## Audit Passes

### 1. First-3-Minute Reviewer Test

Evaluate the manuscript with a busy top-conference/journal reviewer's eyes:

- **Problem significance**: Is this a genuine bottleneck or a contrived setup?
- **Claim-Evidence alignment**: Does every headline contribution in the Abstract/Introduction have an unambiguous empirical or theoretical proof in the Results?
- **Soundness & Fairness**: Are key baselines missing? Are comparisons matched on compute, tuning budget, and splits? Are failure cases acknowledged?
- **Calibrated Scoring**: Assign an honest verdict (`Strong Accept / Weak Accept / Borderline / Weak Reject / Reject`) plus prioritized blockers (`Fatal / Major / Minor`). Never soften scores artificially.

### 2. Quantitative & Claim Integrity Audit

Cross-check manuscript numbers across four surfaces:

1. Prose in Abstract / Introduction / Results
2. LaTeX tables
3. `docs/claims_ledger.md`
4. `datas/README.md`

Flag immediately: mismatched percentages or deltas, boldface placed on non-best metrics, missing variance/error bars, ungrounded `[PENDING]` placeholders, or prose claims exceeding what the cited table actually measured.

### 3. Reference & Citation Verification (`refs.bib`)

- Check every `\cite{}` key exists in `refs.bib` and has no unused/duplicate keys with conflicting metadata.
- Flag suspicious missing venues/years, mismatched author-year citations, or claims attributed to a paper that the paper does not establish.
- Scan LaTeX compile logs for undefined citations (`[?]`) and unresolved `\ref` (`??`).

### 4. Pre-Submission Venue & AI-Tell Gate

Verify the submission package before generating final PDF/archives:

- **Anonymity (Double-Blind)**: No author names, institutions, grant numbers, self-identifying GitHub URLs, personal usernames in file paths, or unblinded acknowledgments in `main.tex` (kept cleanly in `title_page.tex`).
- **Companion Hygiene**: `highlights.tex` has 3–5 bullets and every single bullet is **strictly ≤ 85 characters**; `datas/` includes a complete `datas/README.md`; no `*_old` or build artifacts tracked in Git.
- **Anti-AI Scan**: Flag remaining banned hype terms (*innovative, groundbreaking, paradigm-shifting, delve, tapestry, seamlessly*) and overused em-dash connectors.
- **Page & Template Rules**: Confirm page budget (main text vs. appendix/references) and template rules against current official venue guidelines.

## Output Discipline

- Return structured findings organized by severity (**Blocking / Major / Minor**), quoting exact section/line/key evidence and actionable fix directions.
- Log unresolved blocking actions into `docs/todo.md` cleanly. Do **not** silently rewrite the manuscript unless the user explicitly asks to enter revision/writing mode.

## Optional Rebuttal-Sidecar MCP Acceleration

This skill works **100% standalone** via file inspection and LaTeX CLI checks. If `rebuttal-sidecar` MCP is connected:

- Call `list_paper_manuscripts` to inspect the active submission directory, companions, and baselines.
- Call `read_research_doc` (`key="claims_ledger"`) to audit manuscript numbers against the project ledger.
- Call `trigger_latex_compile` to verify clean compilation and inspect parsed error lines (`log_tail` / `errors`) without cluttering the manuscript directory.
- Call `save_research_doc` (`key="todo"`) to log pre-submission blocking defects into `docs/todo.md`.
