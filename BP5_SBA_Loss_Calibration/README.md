# BP5 - Real-Loan Loss Calibration (SBA 7(a))

**Purpose.** Measure what a lender really loses when a business loan defaults - LGD (loss given default) and EAD (exposure at default) - on real loans: the U.S. Small Business Administration (SBA) 7(a) FOIA (Freedom of Information Act) loan-level files from data.sba.gov. The result replaces the illustrative 40% LGD used in BP3 (IFRS 9 / CECL provisions) and BP4 (dollar view of alerts), and gives BP6 a downturn LGD.

**Why SBA.** The Lombardo et al. (2022) listed-company dataset used in BP1-BP4 has no loan amounts or losses. The SBA files hold every 7(a) loan approved since FY (fiscal year) 1991 - made by US banks and other lenders with an SBA guarantee - with its approved amount, guaranteed share, outcome and charge-off amount. It is public government data (public domain), not any bank's internal book.

**Headline success test (frozen in notebook 01):** on the locked test split (loans approved FY2010-2014), the mean predicted long-run LGD is within 10 percentage points of the realised mean, segments rank in the right order (Spearman >= 0.60), and the downturn LGD is at or above the realised LGD in at least 80% of segments.

**Main standards (aligned to, not approved by):** Basel CRE36.83-36.89 (LGD estimation), EBA/GL/2019/03 (downturn LGD), IFRS 9 5.5.17, ASC 326-20 (CECL), SR 26-2 / OCC Bulletin 2026-13, PRA SS1/23, BCBS 239.

## Notebooks
| # | File | Content | Status |
|---|---|---|---|
| 01 | `BP5_01_business_understanding_policy.ipynb` | Download and certify the SBA files, data-quality rules, splits, development baseline vs the BP3 / BP4 LGD, criteria frozen | Complete (policy 1.1.0) |
| 02 | `BP5_02_modelling.ipynb` | Three candidate LGD models on time folds, champion, downturn add-ons, upper-bound sensitivity | Complete (champion LightGBM) |
| 03 | `BP5_03_validation_deployment.ipynb` | Ten frozen criteria on the locked test split, wider validation battery, monitoring view, LGD-service self-test | Complete (all 10 criteria met) |
| 04 | `BP5_04_impact_reporting_packaging.ipynb` | Governance decision, real-loan LGD for the corporate book, re-statement of BP3 provisions and the BP4 dollar view, service speed fix, model card, change log, rollup | Complete |
| 05 | `BP5_05_executive_report.ipynb` | Executive report in Word, Excel, PowerPoint, PDF, interactive HTML and a Power BI package | Built |

## Data
| Item | Location |
|---|---|
| Raw SBA files (byte-for-byte, SHA-256 in the manifest) | `raw_datasets/sba/` (about 700 MB; never pushed to GitHub) |
| Certified splits and data certificate | `data/gold/sba/` (`sba_7a_development.parquet`, `sba_7a_test.parquet` - read only through `bp5.open_test`, logged - `sba_7a_recent.parquet`, `sba_7a_certificate.json`) |
| Shared library | `src/ccr_model/bp5.py`; tests in `tests/test_bp5_sba.py` |

Borrower and lender names, addresses and identifiers are never read.

## Folder layout
| Folder | Contents |
|---|---|
| `notebooks/` | The 5 notebooks of this business problem |
| `config/` | `bp5_policy.json` (criteria SHA-256 and data lock, written by notebook 01) |
| `artifacts/` | Summary JSON and CSV files read by later notebooks and the executive rollup |
| `models/` | LGD model and downturn add-ons |
| `reports/` | `word/`, `excel/`, `powerpoint/`, `pdf/`, `html/`, `powerbi/`, `charts/` |
| `docs/` | Model card, change log, validation findings |
| `tests/` | Tests for this business problem |

## Standing rules
- Every notebook starts the temperature monitor and WARP runtime (`src/runtime/nb_runtime.py`: 92% CPU (central processing unit) and RAM (random access memory) caps, 20-second hold after each 10 minutes only if a sensor reads 50 C or more).
- Thresholds are frozen in notebook 01 before any model is trained and are never lowered; the data lock stops later notebooks if the SBA data change.
- Assumptions (workout lag, amortisation, guarantee sharing) are labelled ASSUMPTION; numbers come only from the owner's real run.
