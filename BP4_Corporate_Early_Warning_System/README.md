# BP4 - Corporate Early Warning System

**Purpose.** Flag obligors whose credit quality is deteriorating (PD migration, ratio deterioration, drift) early enough for action, with tiered watch-list alerts.

**Headline success test (proposed, frozen in notebook 01):** Default-rate lift among alerted obligors with bootstrap confidence interval excluding 1.0

**Main standards:** SR 26-2 monitoring, BCBS credit-risk principles

## Notebooks
| # | File | Content | Status |
|---|---|---|---|
| 01 | `BP4_01_business_understanding_policy.ipynb` | Business understanding and policy: charter, BP1/BP2 locks, BP2 watch-list benchmark, signal screen, candidates and alert tiers, criteria frozen (SHA-256) before modelling, leakage register, Gate 2 | Built |
| 02 | `BP4_02_modelling.ipynb` | Modelling: signals, three candidate alert models on expanding time folds (development only), champion and tier cut-offs | Not built |
| 03 | `BP4_03_validation_deployment.ipynb` | Validation and deployment: lift, capture, value beyond the watch list and lead time on the test split; alert-service self-test | Not built |
| 04 | `BP4_04_impact_reporting_packaging.ipynb` | Impact and packaging: alert volumes and review workload by tier, alerts by sector and size, model card, change log, rollup | Not built |
| 05 | `BP4_05_executive_report.ipynb` | Executive report: Word, Excel, PowerPoint, PDF, interactive HTML and Power BI package | Not built |

## Folder layout
| Folder | Contents |
|---|---|
| `notebooks/` | The 5 notebooks of this business problem |
| `config/` | This business problem's policy file (written by notebook 01) |
| `artifacts/` | Summary JSON files read by later notebooks and the executive rollup |
| `models/` | Trained models and calibrators (git-ignored if large) |
| `reports/` | `word/`, `excel/`, `powerpoint/`, `pdf/`, `html/`, `powerbi/`, `charts/` |
| `docs/` | Model card, change log, validation findings |
| `tests/` | Unit tests for this business problem |

## Standing rules
- Every notebook starts the temperature monitor and WARP runtime (`src/runtime/nb_runtime.py`: 92% CPU/RAM caps, 20-second hold after each 10 minutes only if a sensor reads 50 C or more).
- Thresholds are fixed in notebook 01 before any model is trained; Gate 1 structural checks stop the notebook if broken; Gate 2 gives an honest verdict.
- Numbers come only from the owner's real run; nothing is fabricated.
- Data input: `data/gold/gold_obligor_year.parquet` (GOLD CERTIFIED, data version dv_e8e2f1a8a5bf).
