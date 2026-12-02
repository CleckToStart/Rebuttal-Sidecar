# Master Design (`master_design.md` / 主文档)

> Maintain this file as the single high-level architectural compass for the research project. Never create `*_old.md` or `*_v2.md` duplicates; commit changes directly in Git.

## 1. Why — Motivation & Research Gap

- **Problem Statement**: What concrete limitation in prior work or real-world systems makes this research necessary?
- **Core Bottleneck**: Why do existing baselines fail on this bottleneck?
- **Target Venue / Audience**: Expected submission venue (e.g., `<JournalAbbr>` / top conference) and positioning.

## 2. How — Method & System Design

- **Key Insight**: The central hypothesis or structural idea behind the proposed approach.
- **Methodology Overview**:
  - Module A: ...
  - Module B: ...
  - Training / Theoretical Guarantee: ...
- **Implementation & Data Boundaries**: Scope of datasets, baselines, and evaluation protocols.

## 3. Expected Outcomes — Hypotheses & Success Criteria

| Hypothesis ID | Quantitative / Qualitative Target | Planned Verification | Linked Claim |
| :--- | :--- | :--- | :--- |
| H1 | Outperform SOTA baseline on primary metric | Main benchmark comparison | C1 |
| H2 | Each core component yields positive ablation gain | Ablation study | C2 |
