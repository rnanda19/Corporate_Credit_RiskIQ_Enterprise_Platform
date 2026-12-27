# BP6 - Capital and Stress Testing

**Purpose.** Measure the Basel IRB (internal ratings-based) credit-risk capital of the corporate book from the BP1 PDs, the BP2 grades and the BP5 real-loan LGD (loss given default); stress losses, RWA (risk-weighted assets) and the CET1 (Common Equity Tier 1) ratio under the BP3 scenarios and an SBA (U.S. Small Business Administration) real-loan downturn replay; and find, in a reverse stress test, how severe a year must be before the capital buffer is breached.

**Headline success tests (frozen in notebook 01):** the IRB formula reproduces the Basel Committee's 19 published risk weights; closed-form capital matches a 1-million-scenario Monte Carlo loss distribution; the CET1 ratio stays at or above 7.0% in the severe scenario; IRB capital covers the SBA real-loan downturn.

**Main standards (aligned to, not approved by):** Basel Framework CRE31 (IRB formula), CRE32 (foundation IRB LGD), CRE36 (advanced IRB, downturn LGD), RBC20 (output floor), BCBS stress testing principles (2018), SR 26-2 / OCC Bulletin 2026-13, PRA SS1/23.

## Notebooks
| # | File | Content | Status |
|---|---|---|---|
| 01 | `BP6_01_business_understanding_policy.ipynb` | Inputs from BP1-BP5 locked, IRB formula checked against the Basel reference, baseline capital (standardised, foundation and advanced IRB, output floor), scenarios including the SBA replay, criteria frozen | Built |
| 02 | `BP6_02_modelling.ipynb` | Capital engine, Monte Carlo loss distribution, stress engine, CET1 path, reverse stress test | Built |
| 03 | `BP6_03_validation_deployment.ipynb` | Ten frozen criteria, back-test on 2015-2017 defaults, rebuild, sensitivities, capital-service self-test (`services/bp6_capital`) | Built |
| 04 | `BP6_04_impact_reporting_packaging.ipynb` | Governance decision, capital plan and management actions, foundation vs advanced IRB, pricing input, monitoring, model card, change log, rollup | Built |
| 05 | `BP6_05_executive_report.ipynb` | Executive report in Word, Excel, PowerPoint, PDF, interactive HTML (stress lab, pricing what-if) and a Power BI package | Built |

## Inputs
| Input | From |
|---|---|
| Grades and PDs of the 2015-2017 book (best estimate and regulatory) | BP2 (`BP2_03_test_grades.parquet`, `BP2_02_master_scale.csv`) on the BP1 champion |
| Systematic-factor history and the four scenarios | BP3 (`BP3_01_credit_cycle.csv`, `BP3_02_scenarios.csv`) |
| Long-run and downturn LGD | BP5 (`99_Executive_Rollup/artifacts/BP5_rollup.json`), validated on SBA 7(a) loans |
| Annual SBA 7(a) charge-off rates | BP5 certified SBA data (`data/gold/sba/`) |

Exposure per company-year, maturity and the capital base are ASSUMPTIONS (the listed-company dataset has no loan amounts). Shared library: `src/ccr_model/bp6.py`; tests in `tests/test_bp6_capital.py`.

## Folder layout
| Folder | Contents |
|---|---|
| `notebooks/` | The 5 notebooks of this business problem |
| `config/` | `bp6_policy.json` (criteria SHA-256 and inputs lock, written by notebook 01) |
| `artifacts/` | Summary JSON and CSV files read by later notebooks and the executive rollup |
| `models/` | Capital and stress model |
| `reports/` | `word/`, `excel/`, `powerpoint/`, `pdf/`, `html/`, `powerbi/`, `charts/` |
| `docs/` | Model card, change log, validation findings |
| `tests/` | Tests for this business problem |

## Standing rules
- Every notebook starts the temperature monitor and WARP runtime (`src/runtime/nb_runtime.py`: 92% CPU (central processing unit) and RAM (random access memory) caps, 20-second hold after each 10 minutes only if a sensor reads 50 C or more).
- Thresholds are frozen in notebook 01 before any stress model is run and are never lowered; changes are logged in `governance/policy_change_log.csv`.
- Assumptions are labelled ASSUMPTION; numbers come only from the owner's real run.
