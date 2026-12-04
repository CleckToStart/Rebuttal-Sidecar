---
name: literature-and-evidence
description: Conduct structured academic literature discovery, prior-art positioning, dated recent-paper overlap monitoring, explicit study screening (when requested on supplied records), and verified BibTeX curation with zero citation fabrication. Keeps findings grounded in docs/master_design.md and refs.bib.
license: MIT
metadata:
  author: CleckToStart
  version: "1.0.0"
  repository: "https://github.com/CleckToStart/Rebuttal-Sidecar"
---

# literature-and-evidence

Retrieve, verify, position, and screen scholarly prior art without hallucinating references or confusing broad exploration with formal systematic screening.

> **Language mandate (简体中文)**: All user-facing literature syntheses, comparison matrices, preprint overlap watches, systematic screening logs, and `docs/` updates **MUST be written in Simplified Chinese** (preserving original English paper titles, author names, and BibTeX metadata verbatim inside citations and `refs.bib`).

## When to Use

- Mapping the related-work landscape, SOTA baselines, datasets, and evaluation benchmarks for a new paper
- Scanning recent arXiv / OpenReview / top-venue preprints to detect novelty overlap or new competitor baselines
- Explicitly screening a supplied batch of candidate papers/abstracts against formal inclusion/exclusion criteria
- Curating clean, verified `.bib` entries for `docs/manuscripts/<JournalAbbr>_manuscript/refs.bib`

## Modes & Strict Boundaries

### 1. Broad Related-Work Discovery & Gap Positioning

Group retrieved prior art by **core mechanism and assumption**, not as a chronological shopping list ("Author A did X. Author B did Y."):

- Extract for each cluster: *(a) shared assumption*, *(b) what it solves*, and *(c) exact structural gap your work addresses*.
- Produce a crisp **Comparison Matrix** comparing prior art vs. your approach across setting, assumptions, complexity/cost, and capabilities.
- Summarize the verified positioning gaps in `docs/master_design.md` (standalone `docs:` commit).

### 2. Dated Preprint & Competitor Overlap Watch

When checking recent preprints (arXiv, OpenReview, venue proceedings):

- Record the **exact scan date**, search queries, and venue/time window.
- Highlight newly surfaced baselines or concurrent work (`delta since last check`), classifying overlap severity (`Direct Conflict / Partial Mechanism Overlap / Useful Baseline`) and suggesting concrete differentiation points.

### 3. Explicit Study Screening Boundary

Only execute formal **systematic study screening** (title/abstract screening, full-text eligibility, conflict adjudication, PRISMA counts) when the user **explicitly asks to screen supplied records**:

1. Lock explicit **Inclusion / Exclusion Criteria** before evaluating records.
2. Screen records systematically, logging an explicit disposition and short reason code for every exclusion.
3. Preserve ambiguous edge cases for explicit user adjudication; never auto-trigger screening simply because `.bib` or `.csv` exports exist in the workspace.

## Zero-Hallucination Citation Rules

- **Verify before citing**: Cite only papers whose title, authors, venue, year, and core claim you directly observed in user-supplied documents, workspace `.bib` files, or verified search/web outputs during the current session.
- **Never guess metadata**: Do not reconstruct DOIs, arXiv IDs, page numbers, or author lists from memory. If an entry cannot be verified cleanly, tag it **`[UNVERIFIED — verify metadata before submission]`**.
- **Preserve claim fidelity**: Never exaggerate what a prior work claims or fails to solve in order to manufacture an artificial gap.

## Output Contracts

- Store verified BibTeX keys cleanly inside `docs/manuscripts/<JournalAbbr>_manuscript/refs.bib` (flat at the manuscript root alongside `main.tex`).
- Update positioning gaps and newly added competitor baselines in `docs/master_design.md` and `docs/todo.md`.

## Optional Rebuttal-Sidecar MCP Acceleration

This skill works **100% standalone** via search/web tools, `.bib` files, and `docs/*.md`. If `rebuttal-sidecar` MCP is connected:

- Call `read_research_doc` to cross-check newly discovered prior art against `master_design.md` and `claims_ledger.md`.
- Call `list_paper_manuscripts` to locate the active submission directory and its `refs.bib` path before inserting verified citations.
- Call `save_research_doc` to log urgent competitor baselines or missing citations directly into `docs/todo.md`.
