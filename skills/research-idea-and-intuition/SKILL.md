---
name: research-idea-and-intuition
description: Formulate, narrow, stress-test, and sharpen academic research ideas before investing months into experiments or prose. Distills PhD-mentor research intuition, Socratic problem scoping, the 5-Dimension Value Framework (Higher/Faster/Stronger/Cheaper/Broader), MECE contribution sharpening, and concept-only peer review gates.
license: MIT
metadata:
  author: CleckToStart
  version: "1.0.0"
  repository: "https://github.com/CleckToStart/Rebuttal-Sidecar"
---

# research-idea-and-intuition

Transform vague research topics into falsifiable questions, crisp contributions, and reviewer-ready scientific framing before committing code or drafting manuscript prose.

> **Language mandate (简体中文)**: All user-facing outputs from this skill — Socratic scoping notes, 5-Dimension value evaluations, concept-only review verdicts, and updates to `docs/master_design.md` / `docs/claims_ledger.md` — **MUST be written in Simplified Chinese** using the canonical Chinese templates.

## When to Use

- The user starts with a broad topic, tentative paper title, or rough intuition and needs a concrete research question
- Stress-testing whether an idea has genuine novelty, non-trivial mechanism, and publishable value
- Rescuing a weak or incremental concept into a defensible angle (e.g., sharper trade-off, cleaner theoretical framing, or stronger problem formulation)
- Writing or refining the problem motivation and expected outcomes in `docs/master_design.md`

## Core Research Intuition & Workflow

### 1. Socratic Problem Narrowing First

When the user brings a broad domain interest or rough topic without a falsifiable question, **do not jump straight to outlines or architecture blocks**. Ask 2–4 razor-sharp scoping questions to pin down:

1. **Concrete failure mode**: Where exactly do SOTA baselines break today, and under what realistic constraint?
2. **Root causal bottleneck**: *Why* does that failure happen structurally (not merely "existing work is slow/inaccurate")?
3. **Falsifiable hypothesis**: What observable behavior or theorem would prove your insight right—or wrong?

### 2. Evaluate on the 5-Dimension Value Framework

Audit every candidate idea along **Higher, Faster, Stronger, Cheaper, Broader**:

| Dimension | Core Question to Answer | Red Flag (Pseudo-Innovation) |
| :--- | :--- | :--- |
| **Higher** | Does it strictly push the ceiling metric without unfair compute/data tricks? | Marginal gain inside noise bars |
| **Faster** | Does it achieve step-function speedup at equivalent quality? | Faster only on toy inputs |
| **Stronger** | Does it add robustness, safety, interpretability, or out-of-distribution generalization? | Requires fragile extra hyperparameters |
| **Cheaper** | Does it cut parameters, memory, annotations, or FLOPs by an order of magnitude? | Trades one hidden bottleneck for another |
| **Broader** | Does it unlock previously intractable settings, modalities, or constraints? | Overfit to one synthetic benchmark |

> **Intuition rule**: Top-venue reviewers reward **sharp, honest trade-offs** far more than adding three extra neural modules to chase a +0.3% score bump.

### 3. Sharpen Contributions (MECE & 3-Minute Reviewer Test)

Top reviewers form their accept/reject instinct in the first **3 minutes**. Stress-test the contribution list before writing code:

- **MECE test**: Each claimed contribution must be **Mutually Exclusive** (distinct pillars: Problem Formulation / Mechanism / Empirical Discovery) and **Collectively Exhaustive** for proving the central thesis.
- **Eliminate pseudo-contributions**: Engineering boilerplate ("we implement a clean PyTorch pipeline") and generic combinations ("we combine A + B") are not contributions unless you isolate a non-obvious interaction law.

### 4. Ruthless Concept-Only Review Gate

Separate **concept evaluation** from later **experiment/manuscript review**:

- Inspect the idea purely on **Value, Novelty, Insight, and Mechanism Coherence**.
- Issue an unvarnished verdict — **`Strong Accept` / `Borderline (Rescue Needed)` / `Reject & Pivot`** — never inflate praise to sound encouraging.
- When issuing `Reject & Pivot` or `Borderline`, supply 2 concrete **rescue routes** (re-scope the setting, invert the assumption, or turn an empirical bottleneck into the core finding).

### 5. Vibe Research Guardrails

AI can accelerate brainstorming and literature contrast, but **scientific taste remains strictly human-owned**:

- Keep decision accountability, hypothesis selection, and negative-result honesty grounded in real evidence.
- Record settled motivation, mechanism, and expected targets into `docs/master_design.md` and seed provisional claims in `docs/claims_ledger.md` in a standalone `docs:` Git commit before heavy implementation starts.

## Gotchas

- **Jumping to complex architectures before diagnosing why baselines fail**: Produces bloated "A + B + C" methods with fragile ablations.
- **Confusing concept review with missing results**: Judge whether the *question and mechanism* justify running experiments, rather than grading empty result tables.
- **Writing vague buzzword claims**: Replace *"novel adaptive framework"* with the exact structural mechanism and measurable consequence.

## Optional Rebuttal-Sidecar MCP Acceleration

This skill works **100% standalone** with plain Markdown files (`docs/master_design.md`, `docs/claims_ledger.md`) and Git. If `rebuttal-sidecar` MCP is active in your workspace:

- Use `read_research_doc` (`key="master_design"` or `"all"`) to review the current project thesis and claims before scoping.
- Use `save_research_doc` to persist updated problem motivation, mechanism, and seeded claims directly into `docs/master_design.md` and `docs/claims_ledger.md` with immediate UI sync.
