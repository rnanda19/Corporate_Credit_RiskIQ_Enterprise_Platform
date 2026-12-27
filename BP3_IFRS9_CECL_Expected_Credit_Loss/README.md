# BP3 - IFRS 9 / CECL Expected Credit Loss

**Purpose.** Lifetime PD (probability of default) term structures by BP2 grade, IFRS 9 (International Financial Reporting Standard 9) staging with SICR (significant increase in credit risk) rules, and 12-month / lifetime ECL (expected credit loss) plus CECL (Current Expected Credit Loss, ASC 326) lifetime loss, weighted over credit-cycle scenarios.

**Data.** Only the project dataset (Lombardo et al. 2022, public US listed-company bankruptcy data - not bank data). The credit cycle comes from the dataset's own yearly default rates (Vasicek single-factor model). LGD (loss given default), exposure, interest rate and scenario weights are ASSUMPTIONS.

**Headline success test (frozen in BP3_01):** observed 2-year and 3-year cumulative defaults on the 2015-2017 test split inside the cycle-adjusted 95% interval of the predicted term structure; staging and ECL criteria as frozen in `config/bp3_policy.json`.

**Builds on:** BP1 champion PD model (validated) and BP2 master scale (packaged) - fingerprints checked in every notebook.

## Notebooks
| # | File | Content | Status |
|---|---|---|---|
| 01 | `BP3_01_business_understanding_policy.ipynb` | Locks, development baseline (cumulative default rates, migration, credit cycle), candidates, frozen criteria | Ready to run |
| 02 | `BP3_02_modelling.ipynb` | Term structure, scenarios, SICR rule and ECL engine chosen on development data | Not built |
| 03 | `BP3_03_validation_deployment.ipynb` | 1-3 year back-tests and staging back-test on the test split, ECL engine self-test | Not built |
| 04 | `BP3_04_impact_reporting_packaging.ipynb` | ECL and coverage by stage, IFRS 9 vs CECL, scenario sensitivity, model card, rollup | Not built |
| 05 | `BP3_05_executive_report.ipynb` | Executive report: Word, Excel, PowerPoint, PDF, interactive HTML, Power BI package, SMART recommendations | Not built |

## Folder layout
| Folder | Contents |
|---|---|
| `notebooks/` | The 5 notebooks of this business problem |
| `config/` | Frozen policy `bp3_policy.json` (written by BP3_01) |
| `artifacts/` | Summary JSON, CSV and Parquet results read by later notebooks and the executive rollup |
| `models/` | ECL model record (term structure, scenarios, SICR rule) |
| `reports/` | `word/`, `excel/`, `powerpoint/`, `pdf/`, `html/`, `powerbi/`, `charts/` |
| `docs/` | Model card, change log |
| `tests/` | Reserved; unit tests live in the project `tests/` folder (`tests/test_bp3_ecl.py`) |

## Standing rules
- Every notebook starts the temperature monitor and WARP runtime (`src/runtime/nb_runtime.py`: 92% CPU/RAM caps, 20-second hold after each 10 minutes only if a sensor reads 50 C or more).
- Criteria and selection rules are frozen in BP3_01 before any model is built; the test split is read once, in BP3_03, and logged.
- Numbers come only from the owner's real run; nothing is fabricated.
