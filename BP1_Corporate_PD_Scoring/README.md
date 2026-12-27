# BP1 - Corporate PD Scoring

**Purpose.** Predict each obligor's 1-year PD (probability of default) from point-in-time financial statements, with a monotone champion model, calibrated best-estimate and regulatory PDs, and SHAP (SHapley Additive exPlanations) reason codes.

**Status: COMPLETE - VALIDATED AND PACKAGED** (policy v1.2.0, SHA-256 (Secure Hash Algorithm 256-bit) 77ed8ed5..., champion LightGBM (monotone), fingerprint cff7ac85...). Run on the owner's laptop, 11 Dec 2026.

**Headline success test (frozen in BP1_01, policy v1.2.0):** test AUC (area under the ROC curve) >= 0.80 on 2015-2017 and AUC uplift over the Altman Z-score >= 0.03 with the paired-bootstrap 95% interval above 0. Result: AUC 0.9228 vs Altman 0.7944 (uplift +0.1284, 95% +0.0906 to +0.1657); 14 of 14 frozen criteria met.

**Main standards (aligned to - not an approval):** SR 26-2 / OCC (Office of the Comptroller of the Currency) Bulletin 2026-13 (issued 17 Apr 2026, replaces SR 11-7), PRA (Prudential Regulation Authority) SS1/23, Basel CRE36/CRE32/CRE31, IFRS 9 (International Financial Reporting Standard 9) / CECL (Current Expected Credit Loss), BCBS 239 (Basel Committee on Banking Supervision risk-data principles), ECOA (Equal Credit Opportunity Act) / Regulation B.

## Notebooks
| # | File | Content | Status (verdict of the owner's run) |
|---|---|---|---|
| 01 | `BP1_01_business_understanding_policy.ipynb` | Charter, population, Altman benchmark, train-only feature screen, frozen criteria | Run - POLICY FROZEN - READY FOR MODELLING |
| 02 | `BP1_02_modelling.ipynb` | 5 model families, 4 rolling time folds, champion, calibration to the long-run average | Run - CHAMPION SELECTED - REVIEW REQUIRED (1 preview gate: decile inversions 2 vs 1; reviewed and accepted as F-BP1-001, not significant) |
| 03 | `BP1_03_validation_deployment.ipynb` | Sealed test split, 14 frozen criteria, findings register, FastAPI scoring-service self-test | Run - VALIDATED - ALL FROZEN CRITERIA MET ON THE TEST SPLIT |
| 04 | `BP1_04_impact_reporting_packaging.ipynb` | Decision value vs Altman, IRB (internal ratings-based) capital view, model card, SHA-256 manifest, rollup feed | Run - BP1 COMPLETE - VALIDATED AND PACKAGED |
| 05 | `BP1_05_executive_report.ipynb` | Executive report: Word, Excel, PowerPoint, PDF, interactive HTML, Power BI package, SMART recommendations | Run - 6 formats generated |

## Open items
- F-BP1-002 (calibration shape by PD band) - Open, monitoring; handed to BP2 (grade-level tests in BP2_03).
- Recommendation R8 - build and test the scoring container in CI before deployment.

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
