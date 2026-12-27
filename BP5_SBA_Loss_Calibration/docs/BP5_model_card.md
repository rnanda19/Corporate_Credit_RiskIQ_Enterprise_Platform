# BP5 model card - CCR-BP5-LGD-001

| Item | Value |
|---|---|
| Model | CCR-BP5-LGD-001 - real-loan LGD (loss given default) calibration on SBA 7(a) charge-offs, with a downturn LGD |
| Purpose | evidence-based LGD for the corporate book (BP3 provisions, BP4 dollar view, BP6 capital) in place of the illustrative 40% |
| Data | U.S. Small Business Administration 7(a) FOIA loan-level files, release as of 2026-09-30 (data.sba.gov, public domain): 1,976,761 loans read; real loans made by US lenders with an SBA guarantee - public government data, not any bank's internal book |
| Definitions | default = charged off; LGD = loss / approved amount (EAD = full commitment); downturn = charge-offs in 2009-2011 |
| Champion | lightgbm - chosen on 5 expanding time folds (validate FY2005-2009) by the frozen BP5_01 rule: 1 of 3 eligible; lowest MAE 0.1386; within the 0.005 tie band: lightgbm; preference order -> lightgbm |
| Policy | v1.1.0 (42108a939bba98d5...) |
| Validation | BP5 MODEL VALIDATED - ALL 10 CRITERIA MET on the locked FY2010-2014 test split (14,308 charge-offs) |
| Test results | realised LGD 67.6% vs predicted 70.7% (error +3.12 pp, 95% interval +2.75 to +3.46); segment Spearman 0.876; weighted segment error 3.27 pp; downturn >= realised in 100% of segments; skill vs naive 25.2% |
| Real-loan LGD for the corporate book | central (SBA loans over $1.0M) 55.8%; whole book 71.4%; downturn 75.8% |
| Re-statement | BP3 average IFRS 9 provision $316.9M -> $441.9M at the central LGD |
| Service | services/bp5_lgd (FastAPI, port 8005): single-loan p95 44.2 ms after the speed fix; parity 0.0e+00 |
| Governance decision | Approve the LGD model for use as real-loan LGD evidence, with quarterly monitoring (Model developer (decision delegated by the project owner, 2026-12-11), 2026-12-27) |
| Open findings | F-BP5-005 |
| Fingerprints | model content 0ec54b090d09af28... (independent of build time and thread count); development data 8f12abd921e4d5fb... |
| Limits | US small businesses with a government guarantee, not listed corporates; losses gross of post charge-off recoveries; balance at default not published (EAD = approved amount); the recent book (FY2015 onward) has shifted - see F-BP5-005 |

## Findings

| ID | Area | Severity | Status | Decision |
|---|---|---|---|---|
| F-BP5-001 | LGD assumption in BP3 / BP4 | Medium | Closed - re-stated in BP5_04 | re-stated in BP5_04 and carried to the executive rollup; BP3 and BP4 reports keep their published (illustrative) figures with a pointer to this re-statement |
| F-BP5-002 | Population | Low | Closed - accepted (disclosed) | SBA LGD used as real-loan evidence for the LGD assumption, not as a like-for-like transfer; disclosed in every report |
| F-BP5-003 | EAD and recoveries | Low | Closed - accepted (disclosed) | EAD x LGD reproduces the actual loss; disclosed that LGD on a drawn balance would be higher and that losses exclude recoveries |
| F-BP5-005 | Population shift (monitoring) | Medium | Open - accepted with conditions | Approve the LGD model for use as real-loan LGD evidence, with quarterly monitoring (2026-12-27). Condition: quarterly PSI (population stability index) and realised-LGD monitoring; re-develop on FY2010-2019 approvals at the first annual review once those cohorts have seasoned. Threshold not changed. |
