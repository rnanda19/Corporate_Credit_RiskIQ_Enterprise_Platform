# 99 - Executive Rollup

Combines the saved results of all 6 business problems into one executive package. It **reads saved rollup feeds, summaries, the findings register and the model inventory only, and recomputes no model**.

Notebook: `notebooks/99_Executive_Rollup.ipynb` (run after every BP's notebook 05).

## What it checks
The model chain: the BP2 master scale equals the BP6 grade PDs; the BP5 LGD and content fingerprint are the ones locked in BP6; BP5 re-stated the published BP3 provision; BP2 and BP6 use the same book.

## Outputs (`reports/`)
| Format | Content |
|---|---|
| `word/` | Executive report: platform scorecard, model chain, value view, capital and stress, governance, all recommendations, data-source footer and Appendix A |
| `excel/` | **Assumptions and calculator** sheet first (yellow inputs, live formulas: LGD re-statement, target CET1 and its cost), then the dashboard, SMART recommendations, data source and every table with filters |
| `powerpoint/` | Executive deck with the data source on every content slide |
| `pdf/` | Executive report in PDF |
| `html/` | Offline interactive dashboard: business-problem and severity filters, LGD what-if, target-CET1 calculator, findings and actions search, light/dark theme |
| `powerbi/` | Empty `.pbix` placeholder, data tables and a build guide |
| `charts/` | Charts used in the reports |

Money is shown in B/M form; BENEFIT, COST CONTEXT and PORTFOLIO SCALE are never added together. One feed drives every format. `artifacts/` holds the six BP rollup feeds and the rollup summary.
