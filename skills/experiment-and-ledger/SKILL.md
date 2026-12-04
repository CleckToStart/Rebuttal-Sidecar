---
name: experiment-and-ledger
description: Design rigorous academic experiment protocols, enforce Proposed/Executed/Verified evidence discipline, analyze ablations and failure modes, and keep docs/claims_ledger.md, docs/todo.md, and datas/README.md synchronized after every iteration. Strictly excludes plotting or figure drawing.
license: MIT
metadata:
  author: CleckToStart
  version: "1.0.0"
  repository: "https://github.com/CleckToStart/Rebuttal-Sidecar"
---

# experiment-and-ledger

Bridge scientific claims and empirical proof cleanly: design fair benchmarks and ablations, audit actual run outputs without conflating plans with observations, and close every iteration loop in `docs/`.

> **Scope note**: This skill governs experiment design, execution discipline, diagnostics, and tabular/ledger tracking. It **does not** generate charts or diagrams.
>
> **Language mandate (简体中文)**: All user-facing documents written or updated by this skill — `docs/claims_ledger.md`（证据台账）, `docs/todo.md`（待办事项与预算排期）, `datas/README.md`（数据溯源说明）, experiment logs, and analysis summaries — **MUST be written in Simplified Chinese** following the canonical templates in `research-docs-workflow/assets/` (`| ID | 结论 | 精确数字 | 数据与记录出处 | 强度 |` with `A / B / C / 已证` grading and `P0–P3` prioritized TODOs).

## When to Use

- Planning benchmark suites, baselines, metrics, and ablation matrices before launching runs
- Auditing experiment logs, analyzing surprising or negative results, and diagnosing failure boundaries
- Updating `docs/claims_ledger.md` and `docs/todo.md` immediately after an experiment round or AI engineering session
- Recording data provenance in `docs/manuscripts/<JournalAbbr>_manuscript/datas/README.md`

## Workflow Steps

### 1. Anchor Every Experiment to `docs/claims_ledger.md`

Never run "nice-to-have" sweeps without a hypothesis. Every planned run must map explicitly to a Claim ID (`C1`, `C2`, ...) or Hypothesis (`H1`, `H2`, ...) in `docs/claims_ledger.md`:

- **Main Comparison**: Select strong, recent, fair baselines tuned under matched compute/data budgets. Report primary + efficiency/cost metrics (accuracy, latency, memory, variance across seeds).
- **Causal Ablations**: Isolate *each* architectural component or assumption one factor at a time to verify why the gain happens rather than merely stacking parts.
- **Stress & Boundary Tests**: Include sensitivity sweeps, out-of-distribution splits, or explicit failure cases to establish credible boundaries.
- **Appendix Table Defense**: Do not put unpolished raw tables into the appendix; report multi-seed variance/confidence intervals on quantitative appendix tables too (or explicitly mark secondary runs as *exploratory/illustrative*), because AI-assisted reviewers weigh deep-appendix tables equally with main results.

### 2. Enforce Strict Evidence State Discipline

Never blur the line between intended, raw, and verified evidence:

| Evidence State | Definition | Allowed Usage |
| :--- | :--- | :--- |
| **`Proposed`** | Experiment designed or queued; no run logs yet | Planning only — **never** write as observed results in prose or tables |
| **`Executed`** | Script ran and produced raw metrics/logs | Preliminary analysis — inspect seeds, leaks, and hyperparameters before trusting |
| **`Verified`** | Checked against clean eval split, seeds, and baselines; lineage logged in `datas/README.md` | Cleared for manuscript tables and `claims_ledger.md` `Verified` status |

- **Preserve negative findings**: If an ablation disproves a sub-hypothesis, record it honestly in `docs/todo.md` and adjust the claim scope rather than hiding or cherry-picking runs.

### 3. Enforce Data Lineage (`datas/README.md`)

Whenever raw logs or aggregated result tables are copied into `docs/manuscripts/<JournalAbbr>_manuscript/datas/`:

- Immediately update `datas/README.md` with exact source run ID, generating script path, preprocessing/aggregation command, seed count, and target manuscript table/section.
- Unexplained `.csv`/`.json` result files without a `datas/README.md` entry are a blocking defect during pre-submission checks.

### 4. Close Every Iteration Loop in Git

After every completed experiment round or diagnostic session:

1. Update supporting entries in `docs/claims_ledger.md` (`| ID | 结论 | 精确数字 | 数据与记录出处 | 强度 |`, tagging `A / B / C / 已证` and isolating calibration vs. confirmation/post-unlock protocols cleanly).
2. Update completed milestones, open anomalies, prioritized `P0–P3` next actions, and budget status in `docs/todo.md` (`待办事项与预算排期`).
3. Cross-check both files against `docs/master_design.md` (`课题主文档`) in Simplified Chinese to ensure no goal drift.
4. Commit the documentation update cleanly in its own standalone Git commit (e.g., `docs: record exp-04 ablation results in ledger and todo`), separate from training code changes.

## Gotchas

- **Using stale baselines or leaked validation numbers**: Double-check split hygiene and matched tuning budgets before locking a table.
- **Drafting placeholder/interpolated numbers**: Leave unexecuted table cells as `[PENDING: exp-id]` so nothing synthetic leaks into a manuscript.
- **Forgetting where Table 2 numbers came from during rebuttal**: Enforce `datas/README.md` at the moment numbers enter `datas/`.

## Optional Rebuttal-Sidecar MCP Acceleration

This skill runs **100% standalone** via standard scripts, `datas/README.md`, and `docs/*.md`. If `rebuttal-sidecar` MCP is connected:

- Use `read_research_doc` to inspect current `claims_ledger` targets and open `todo` blockers before designing a new run.
- Use `save_research_doc` to persist updated run IDs, verified metrics, and post-round TODO items cleanly to `docs/claims_ledger.md` and `docs/todo.md`.
- Note: Rebuttal Sidecar automatically skips `<JournalAbbr>_manuscript/datas/` during LaTeX sandbox builds and file watching, so placing raw experiment files there never slows down paper compilation.
