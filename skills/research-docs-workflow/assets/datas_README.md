# Manuscript Data Lineage (`datas/README.md`)

> Document the exact origin, version, preprocessing script, and target figure/table for every raw and processed data file placed under `datas/` so numbers stay reproducible during peer review and rebuttal.

## Data Inventory

| File / Folder | Type (Raw / Processed) | Source / Benchmark / Script | Command or Preprocessing Steps | Used By Figure / Table |
| :--- | :--- | :--- | :--- | :--- |
| `raw_results.csv` | Raw | `exp-01` run on `<date>` | Direct export from evaluation harness | Table 1 |
| `ablation_summary.csv` | Processed | `scripts/aggregate_ablation.py` | Aggregated mean ± std across 5 seeds | Figure 2, Table 3 |

## Reproducibility Notes

- Random seeds, hardware environment, or dataset split versions relevant to regenerating these numbers.
