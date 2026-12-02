# Claims Ledger (`claims_ledger.md` / 台账)

> Map every paper-worthy innovation point and empirical claim directly to verified experimental runs. Update immediately after each experiment round in a standalone `docs:` commit.

## Innovation & Evidence Table

| Claim ID | Core Claim / Innovation Point | Supporting Experiment (Run ID / Script) | Observed Key Metric | Status | Target Manuscript Section |
| :--- | :--- | :--- | :--- | :---: | :--- |
| C1 | e.g., Proposed method reduces error by X% over baseline | `exp-01` (`scripts/run_main.py`) | `+2.4%` vs SOTA | Verified | Introduction / Experiments |
| C2 | e.g., Component M drives stability under noisy inputs | `exp-02` (`scripts/ablate_m.py`) | Variance `-35%` | Pending | Method / Ablation |

## Alignment Check Against `master_design.md`

- [ ] Every active claim supports the primary thesis in `master_design.md`.
- [ ] Every quantitative number cited in `<JournalAbbr>_manuscript/` traces back to an experiment entry above and a source note in `datas/README.md`.
