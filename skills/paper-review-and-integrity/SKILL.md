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
>
> **Language mandate (简体中文)**: All user-facing audit reports, Dual-Track review summaries, integrity findings, and `docs/todo.md` / `docs/claims_ledger.md` updates **MUST be written in Simplified Chinese** (`简体中文`).

## When to Use

- Running a realistic simulated peer review before submission (`审稿 / 硬伤诊断 / 结论站得住吗`)
- Auditing consistency between manuscript numbers, tables, `docs/claims_ledger.md`, and `datas/README.md`
- Verifying every `\cite{}` against `refs.bib` and actual cited findings (`检查引用 / citation-check`)
- Running final double-blind anonymity, page-limit, Highlights character count, and clean build checks

## Dual-Track Pre-Submission AI Review (Mitigating Appendix Bias)

Never evaluate a draft solely by feeding the full PDF (main body + appendix) to an LLM with a generic review prompt. Empirical audits show frontier LLMs draw >50% of weaknesses from deep in the appendix while under-critiquing the opening framing pages (pages 1–5). Always execute a **two-track audit**:

1. **Track 1 — Main-Body-Only Review (Human Proxy)**:
   - Strip all appendix pages and evaluate **only the main body (pages 1–9)**.
   - Focus heavily on the first 5 pages: problem framing, motivation validity, methodological soundness, self-contained presentation (no core intuition or testing procedures buried in the appendix), and whether headline claims match main results.
2. **Track 2 — Full-Paper Detail Audit (AI Technical Auditor)**:
   - Evaluate the **complete PDF (main body + appendix)** explicitly as a technical consistency auditor rather than a novelty judge.
   - Hunt specifically for: (a) equation, loss-weight, notation, or hyperparameter contradictions between main text and appendix, (b) unaddressed confounds or alternative explanations in secondary analyses, and (c) missing statistical defenses (seeds, paired confidence intervals, significance tests).
3. **Weighted Triage**:
   - Label Track 1 findings as **P0 (`[Main]` — Fatal/Core)** and Track 2 findings as **P1 (`[Appendix]` — Consistency/Polish)**. Never let a long list of Track 2 appendix nitpicks distract from fixing a weak main narrative.

## Audit Passes

### 1. First-3-Minute Reviewer Test

Evaluate the manuscript with a busy top-conference/journal reviewer's eyes:

- **Problem significance**: Is this a genuine bottleneck or a contrived setup?
- **Claim-Evidence alignment**: Does every headline contribution in the Abstract/Introduction have an unambiguous empirical or theoretical proof in the Results?
- **Soundness & Fairness**: Are key baselines missing? Are comparisons matched on compute, tuning budget, and splits? Are failure cases acknowledged?
- **Calibrated Scoring**: Assign an honest verdict (`Strong Accept / Weak Accept / Borderline / Weak Reject / Reject`) plus prioritized blockers (`Fatal / Major / Minor`). Never soften scores artificially.

### 2. Quantitative & Claim Integrity Audit

Cross-check manuscript numbers, equations, and definitions across five surfaces:

1. Prose in Abstract / Introduction / Results
2. Main-body LaTeX tables and equations
3. Appendix equations, hyperparameter tables, and auxiliary ablations
4. `docs/claims_ledger.md`
5. `datas/README.md`

Flag immediately: mismatched percentages/notation/loss weights between main text and appendix, boldface placed on non-best metrics, missing variance/error bars, ungrounded `[PENDING]` placeholders, or prose claims exceeding what the cited table actually measured.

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
- Call `audit_paper_insights` to pull layer-1 static fast-screen findings (main/appendix parameter diffs, appendix table stats, AI-tell buzzwords, and `claims_ledger.md` alignment); verify each item directly against the `.tex` source, fix real defects, and call `resolve_insight_finding(finding_id=..., action="dismiss", reason=...)` for confirmed false positives.
- Call `read_research_doc` (`key="claims_ledger"`) to audit main-body and appendix numbers/hyperparameters against the project ledger.
- Call `trigger_latex_compile` to verify clean compilation and inspect parsed error lines (`log_tail` / `errors`) without cluttering the manuscript directory.
- Call `save_research_doc` (`key="todo"`) to log Track 1 (`P0 [Main]`) blockers separately from Track 2 (`P1 [Appendix]`) consistency fixes into `docs/todo.md` so `latexdiff` verification stays prioritized.
