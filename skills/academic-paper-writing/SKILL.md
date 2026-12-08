---
name: academic-paper-writing
description: Draft, structure, polish, and humanize top-venue academic manuscripts and submission companions (Title Page, Highlights, Cover Letter) from verified claims in docs/claims_ledger.md. Enforces Nature-grade funnel narrative, 7-element Introduction logic, evidence-first Results prose, tiered jargon control, and strict anti-AI-tell guardrails. Excludes plotting.
license: MIT
metadata:
  author: CleckToStart
  version: "1.1.0"
  repository: "https://github.com/CleckToStart/Rebuttal-Sidecar"
---

# academic-paper-writing

Draft and refine concise, reviewer-proof scientific prose anchored directly in `docs/master_design.md` and verified entries in `docs/claims_ledger.md`, while stripping AI-generated fluff, excessive benchmark jargon, and hollow overclaims.

> **Scope note**: Focuses strictly on manuscript structure, prose quality, LaTeX section drafting, and submission companion texts. Does **not** draw figures or charts.
>
> **Language mandate (简体中文)**: All user-facing documents (`docs/master_design.md`, `docs/claims_ledger.md`, `docs/todo.md`, `datas/README.md`, outline memos, and revision summaries for the user) **MUST be written in Simplified Chinese**. Only target English-venue LaTeX manuscripts (`main.tex`) and formal English submission companions (`highlights.tex`, `cover_letter.tex`) are written in English.

## When to Use

- Drafting complete sections or structured first drafts directly from `master_design.md` and `claims_ledger.md` (leaving `[PENDING]` markers for unfinished experiments)
- Polishing or compressing Abstract, Introduction, Method, Results, and Discussion prose
- Reducing academic jargon density, replacing leaked internal experiment codes/benchmark slang, and breaking up compressed noun stacks
- Removing robotic "AI-tell" phrasing, empty defensive hedges, and weak transitions ("论文人性化 / 去防御性")
- Authoring companion submission files (`title_page.tex`, `highlights.tex`, `cover_letter.tex`)

## Macro-Structure Blueprints

### 1. Abstract (4-Beat Tight Budget)

Keep every sentence load-bearing across four tight beats (aim for ~200 words for 8-page conference venues):

1. **Context**: Establish the high-stakes problem cleanly in 1 sentence.
2. **Gap**: Pinpoint the exact bottleneck that prior work fails to resolve.
3. **Method & Core Quantitative Advance**: State *what you do* and *how much it improves* using concrete verified metrics (avoid raw fractions or secondary baselines).
4. **Significance**: State what new capability or design principle this enables without hype.

### 2. Introduction (Hourglass / 7-Element Logic Chain)

Never start with "In recent years, deep learning has developed rapidly." Build an airtight logical chain:

1. **Why it matters**: Broad significance tied directly to the target problem.
2. **Existing paradigm**: What the mainstream class of solutions does.
3. **Concrete bottleneck**: Specific empirical or theoretical failure of those approaches.
4. **Root cause**: *Why* that failure is structurally unavoidable under current assumptions.
5. **Core insight**: The single structural idea that breaks the bottleneck.
6. **Method design**: How your mechanism instantiates that insight cleanly.
7. **Sharp MECE contributions**: Concrete bulleted claims matching `docs/claims_ledger.md`. Keep bullets **conceptual** (what we diagnosed/built/proved) rather than re-listing every metric already stated in the Introduction prose.

### 3. Results (Evidence-First Narrative)

- **Lead-in with rationale**: Begin every Results paragraph by stating *what scientific question/hypothesis is tested*, then report exact comparisons, numbers, and conditions.
- **Throttle parenthetical data bombing**: Keep **1–2 core numbers per narrative sentence** in prose; offload raw fractions (e.g., `78/87`, `188/199`), per-split breakdowns, and secondary controls to tables.
- **Traceability**: Every quantitative claim in text must match a verified row in `docs/claims_ledger.md` (leave `[PENDING]` if still running — never invent numbers).

### 4. Related Work, Figure Captions & Discussion

- **Related Work**: Focus on conceptual contrast (assumptions, training-free vs. fine-tuned, black-box vs. white-box, offline vs. inference-time) rather than repeating experiment numbers from Results.
- **Figure Captions**: Keep main-text captions tight (typically 2–3 lines) stating *what takeaway to read*, instead of transcribing every bar or curve label already shown in the figure.
- **Discussion & Limitations**: Distinguish observed results from prospective implications explicitly; state real scope limits and failure conditions directly as boundary facts, not apologetic self-deprecation.

## Micro-Prose Humanization & Anti-AI Guardrails

1. **Direct Scientific Argument First**: State the technical point and the causal reason linking sentences. Adding transition words (*"Furthermore"*, *"Moreover"*) cannot repair a missing logical step.
2. **Strip Defensive Padding**: Delete throat-clearing (*"It is worth noting that"*, *"Importantly"*, *"As can be clearly seen"*), imagined reviewer apologies, and empty praise labels (*"verifiable framework"* without defining what property is verified).
3. **Banned AI-Tell Vocabulary & Punctuation**: Eliminate hollow hype and LLM tics — *innovative, groundbreaking, paradigm-shifting, transformative, delve, tapestry, testament, seamlessly, leverage (as generic verb), unlock the full potential* — and avoid using em-dashes (`—`) as lazy logical connectors.
4. **Calibrate Certainty**: Replace both hype (*"proves conclusively forever"*) and weak double-hedging (*"tends to possibly suggest that it might"*) with evidence-matched verbs (*"demonstrates under X"*, *"indicates"*, *"reduces Y by Z%"*).
5. **Immutable Facts**: Preserve all equations, citations, sample sizes, units, experimental conditions, and negative findings verbatim.

## Jargon Control & Readability Protocol (Anti-Jargon Funnel)

Control technical jargon by **section role** rather than applying uniform density. Prioritize intuitive clarity up front and reserve formal terminology for definitions, methods, and proofs.

### 1. Section-by-Section Jargon Budget
- **Abstract & Introduction (Minimal)**: Sell the intuition, counter-intuitive finding, and core takeaway. Avoid undefined experiment codes, benchmark slang, and stacked compound nouns.
- **Problem Setup, Method & Theory (High Precision)**: Legitimate home for formal terms (e.g., *total-variation ceiling*, *discordant pairs*, *prefix invariance*, *fixed-sequence Clopper–Pearson*). Give one sentence of intuition before attaching the formal label.
- **Experiments & Analysis (Moderate)**: Lead with trends and takeaways, not execution logs.
- **Appendix (Unrestricted)**: Place exact codebase identifiers, manifest filenames, CLI flags, and full ablation grids here.

### 2. Mandatory De-Jargonizing Rules
1. **Ban Leaked Internal Experiment Identifiers in Main Text**:
   - Replace opaque experiment codes (e.g., `Arm N`, `Arm I`, `(N, I)`, `SWE_L2=1`, `M-DUR`, `*.json` manifest IDs) with **semantic, self-explanatory names** in the main text (e.g., *Baseline*, *Freshness-Prompted*, *Same-Prompt*, *Token Cutoff*).
   - Maintain a single reproducibility mapping block in the Appendix (`readable name -> codebase/log identifier`).
   - Expand every acronym on its first appearance in the main text.
2. **Replace Benchmark Slang with Standard Academic English** (especially in Abstract, Introduction, and general ML venues like ICML/NeurIPS/ICLR):
   | Avoid (Benchmark / Codebase Slang) | Prefer (Formal Academic Prose) |
   | :--- | :--- |
   | `gold patch` | `ground-truth patch` / `reference patch` |
   | `gold files` | `target modified files` / `ground-truth files` |
   | `gold-verified probes` | `verified issue tests` / `issue-derived reproduction tests` |
   | `rollout` (outside strict RL) | `run` / `trajectory` / `candidate sample` |
   | `witness` (before formal definition) | `targeted differential test script` (define *witness* in Method if needed) |
3. **Break Up Stacked Noun Chains (Anti-"AI Compression")**:
   - Rewrite phrases with **3+ consecutive modifiers** before a noun (e.g., *normalized self-consistency short-circuit*, *position-debiased cross-suite repository tests*) into **active verb phrases or gerunds** (e.g., *"Exact-match fast path"*, *"Cross-running repository tests"*).
4. **First-Use Plain-English Gate**:
   - In the Abstract, prefer a short plain-English phrase over narrow jargon (e.g., *"one-right/one-wrong pairs"* instead of *"discordant pairs"*).
   - When introducing a reusable technical term in the main text, bind it explicitly once: *"...whenever one patch resolves the task and the other fails (a **discordant pair**)..."*.
5. **No Multi-Section Stat Echoing**:
   - Do not copy-paste the same percentages across Abstract -> Intro body -> Contributions -> Figure captions -> Related Work -> Conclusion. Let each section carry its own level of granularity.

## Appendix Hygiene & Main-Appendix Alignment (Anti-Appendix-Bias Rule)

Modern LLM reviewers (and LLM-assisted human reviewers) weigh every page equally and draw >50% of their weaknesses from the appendix, whereas human reviewers penalize main bodies that hide core intuition or key procedures in supplementary sections. Detailed appendices remain vital for reproducibility—apply these hygiene rules rather than deleting supporting evidence:

1. **Keep the Main Body Self-Contained (For Human Reviewers)**:
   - Core motivation, mechanism intuition, key algorithm/testing flow, and main conclusions **MUST** stand on their own without forcing readers into the appendix.
   - Reserve the appendix strictly for full proofs, exhaustive hyperparameter tables, auxiliary ablations, reproducibility ID mappings, and qualitative case studies.
2. **Enforce Strict Main-Appendix & Cross-Modal Consistency (For AI & Human Reviewers)**:
   - Cross-check all equations, loss weights, notation, dataset splits, and metric definitions between the main body and every appendix subsection. Subtle mismatches (e.g., symbolic weight `T` in a main equation vs. hardcoded `1.0` in Appendix B) trigger automated audit-style rejections.
   - **Symbol & Terminology Hygiene**: Never overload symbols across sections (e.g., do not use $p_1, p_2$ for both candidate patches and $p$-values; do not use $p^*$ for both ground-truth and selected output patches). Keep terminology identical across prose, tables, and figure labels (e.g., if `Rollout` is renamed to `Run`, update all figure boxes and captions).
   - **Cross-Reference Audit**: Verify that `\ref` / `\Cref` labels render the exact environment type (`Observation`, `Lemma`, `Proposition`, `Theorem`) without counter-sharing mismatches.
3. **Defend Every Appendix Experiment**:
   - Do not dump raw, unpolished drafts into the appendix. Include variance, random seeds, or confidence intervals for quantitative appendix tables where feasible, or explicitly label secondary subsections as *exploratory/illustrative* so reviewers do not grade them as primary claims.

### Pre-Output Self-Check (Run Before Finalizing Edits)
1. **Abstract Cold-Read**: Can a reviewer outside this narrow sub-field read the Abstract cleanly without encountering internal codes or dataset field names?
2. **Acronym & Identifier Sweep**: Are all acronyms defined at first use in the main text, and are all filenames/flags moved to the Appendix?
3. **Noun-Stack Scan**: Are method step headers and key topic sentences written with active verbs instead of 4-word noun stacks?
4. **Symbol & Reference Check**: Does every math symbol have one unique meaning across prose, equations, tables, and figures, and do all theorem/lemma references match their actual labels?

## Submission Layout & Companions

Keep all `.tex` / `.bib` / `.cls` / `.bst` sources flat inside `docs/manuscripts/<JournalAbbr>_manuscript/`. When preparing journal companions alongside `main.tex`:

- `title_page.tex`: Full title, authors, affiliations, corresponding email, acknowledgments, and CRediT statement (for double-blind separation).
- `highlights.tex`: 3–5 concise `\item` bullets highlighting key findings, **strictly ≤ 85 characters per bullet**.
- `cover_letter.tex`: Concise letter to the editor summarizing core advance, novelty, and conflict-of-interest declaration.

## Optional Rebuttal-Sidecar MCP Acceleration

This skill works **100% standalone** editing local `.tex` files directly. If `rebuttal-sidecar` MCP is connected:

- Call `read_research_doc` (`key="claims_ledger"` and `"master_design"`) before drafting, and cross-check appendix parameter/result tables against `docs/claims_ledger.md` and `docs/manuscripts/<JournalAbbr>_manuscript/datas/README.md` before freezing the submission PDF.
- Call `list_paper_manuscripts` to inspect discovered `main.tex` and companion documents (`Title Page`, `Highlights`, `Cover Letter`).
- Call `trigger_latex_compile` to verify sandboxed clean/diff PDF builds (and catch missing packages or LaTeX errors cleanly without polluting the repo).
