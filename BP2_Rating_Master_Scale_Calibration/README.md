# BP2 - Rating Master Scale and Calibration

**Purpose.** Turn BP1 PDs (probabilities of default) into a bank-style rating master scale (grades G1..Gn plus D with PD bands) and accurate, stable grade PDs (best estimate and regulatory with the Margin of Conservatism), usable for approval authority, pricing, limits, IFRS 9 (International Financial Reporting Standard 9) / CECL (Current Expected Credit Loss) and capital.

**Status: IN PROGRESS** - policy v1.1.0 (SHA-256 (Secure Hash Algorithm 256-bit) 60204bb7...), approved change from v1.0.0 on 12 Dec 2026: when no candidate is fully eligible, calibration comes first (no grade rejected at 99%), then fewest failed checks, then holdout deviance. No threshold changed; logged in `governance/policy_change_log.csv`. Locked to BP1 champion fingerprint cff7ac85....

**Headline success test (frozen in BP2_01):** on the 2015-2017 test split no grade PD rejected at 99% confidence (one-sided exact binomial and Jeffreys tests), calibration slope 0.8-1.2, observed defaults inside the 95% interval, >= 7 non-default grades + D, max 30% of obligor-years in one grade, AUC (area under the ROC curve) loss from grading <= 0.02, grade PSI (Population Stability Index) <= 0.25.

**Main standards (aligned to - not an approval):** Basel CRE36 / EU CRR (Capital Requirements Regulation) Articles 170 and 180, Basel CRE32 (PD floor), EBA (European Banking Authority) GL/2017/16, ECB (European Central Bank) Guide to internal models and IRB validation reporting (Jeffreys test), SR 26-2 / OCC Bulletin 2026-13, PRA SS1/23, PRA PS1/26 (UK Basel 3.1, published 20 Jan 2026, effective 1 Jan 2027).

## Notebooks
| # | File | Content | Status |
|---|---|---|---|
| 01 | `BP2_01_business_understanding_policy.ipynb` | Charter, BP1 lock, baseline (BP1 out-of-fold deciles), test-power table, 4 candidate scales x 3 grade-PD estimators, frozen criteria, leakage register | Run - POLICY FROZEN v1.1.0 - READY FOR SCALE BUILDING |
| 02 | `BP2_02_modelling.ipynb` | Regenerates BP1 out-of-fold PDs (reproduction check), 12 candidate pairs, frozen selection rule, `models/master_scale.json`, migration, through-the-cycle check | Run - MASTER SCALE BUILT (C1 Doubling 10-grade + Jeffreys) - REVIEW REQUIRED (concentration) |
| 03 | `BP2_03_validation_deployment.ipynb` | Sealed test split, 14 frozen criteria, grade traffic lights, segments, FastAPI rating-service self-test (`services/bp2_rating`) | Run - VALIDATION FINDINGS (11 of 14 criteria met; no grade rejected at 99%) - do NOT re-run (test split already opened) |
| 04 | `BP2_04_impact_reporting_packaging.ipynb` | Governance decision (accept with conditions), grade/band coherence finding, approval and watch-list tiers, capital and pricing grid by grade, model card, manifest, rollup feed | Delivered - to run |
| 05 | `BP2_05_executive_report.ipynb` | Executive report: Word, Excel, PowerPoint, PDF, interactive HTML (`src/reporting/templates/rating_scale_report.html`), Power BI package, SMART recommendations | Delivered - to run |

Shared library: `src/ccr_model/bp2.py` (tested by `tests/test_bp2_scale.py`).

## Folder layout
| Folder | Contents |
|---|---|
| `notebooks/` | The 5 notebooks of this business problem (4 build notebooks + executive report) |
| `config/` | This business problem's frozen policy file (written by notebook 01) |
| `artifacts/` | Summary JSON, CSV and Parquet results read by later notebooks and the executive rollup |
| `models/` | Trained models / master scale (git-ignored if large) |
| `reports/` | `word/`, `excel/`, `powerpoint/`, `pdf/`, `html/`, `powerbi/`, `charts/` |
| `docs/` | Model card, change log, validation findings |
| `tests/` | Reserved; unit tests live in the project `tests/` folder (CI (continuous integration) runs them there) |

## Standing rules
- Every notebook starts the temperature monitor and WARP runtime (`src/runtime/nb_runtime.py`: 92% CPU (central processing unit) / RAM (random access memory) caps, 20-second hold after each 10 minutes only if a sensor reads 50 C or more).
- Thresholds are fixed in notebook 01 before any model is trained; Gate 1 structural checks stop the notebook if broken; Gate 2 gives an honest verdict.
- Numbers come only from the owner's real run; nothing is fabricated.
- Data input: `data/gold/gold_obligor_year.parquet` (GOLD CERTIFIED, data version dv_e8e2f1a8a5bf).

## Policy v1.2.0 - remediation run (20 Dec 2026)
Fixes for the v1.1.0 findings: a monotone recalibration layer before grading (F-BP2-004 / F-BP1-002 shape), candidate C5 with notched low-risk bands (F-BP2-100/101), a new stricter band-coherence criterion, preview-gate findings closed as superseded (F-BP2-010/011), and findings that pass now are closed as remediated with their history kept. No threshold lowered.

Run in order: BP2_01 -> BP2_02 -> BP2_03 -> BP2_04 -> BP2_05.
- BP2_01 archives every v1.1.0 output to `archive/v1.1.0/` (SHA-256 manifest) before writing anything; the v1.1.0 notebooks with their run outputs are in `archive/v1.1.0_notebooks/`.
- BP2_03 opens the 2015-2017 test split a third time; this is logged and recorded as High finding F-BP2-003 (indicative result, to be confirmed through monitoring on the first new outcome year).
