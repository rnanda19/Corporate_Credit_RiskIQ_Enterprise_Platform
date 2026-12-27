# BP5 change log

| Date (UTC) | Change | Detail |
|---|---|---|
| 2026-12-21 | Scope | BP5 rescoped from text signals to real-loan loss calibration on SBA 7(a) data (owner decision) |
| 2026-12-27 | Policy 1.0.0 -> 1.1.0 | thresholds changed: no (definitions only). 1.0.0 -> 1.1.0 approved by the project owner 2026-12-27: 'P I F' status fix (data) and EAD = approved amount / LGD = loss / approved amount (amortised balance invalid: 46.6% of development charge-offs after scheduled maturity). Before any model; test split unopened; no threshold changed. |
| 2026-12-27 | Data certified, policy frozen | v1.1.0 (42108a939bba98d5...); SBA release as of 2026-09-30 |
| 2026-12-27 | Model built | lightgbm (content 0ec54b090d09af28...); first build |
| 2026-12-27 | Validation | BP5 MODEL VALIDATED - ALL 10 CRITERIA MET |
| 2026-12-27 | Service | single-loan requests on 1 thread: p95 47.3 ms -> 44.2 ms; model and LGD values unchanged (parity 0e+00) |
| 2026-12-27 | Governance decision | Approve the LGD model for use as real-loan LGD evidence, with quarterly monitoring - BP5_03 (policy v1.1.0): 10 of 10 frozen criteria met on the locked FY2010-2014 test split; the test split may not be used to re-fit the model or the downturn add-ons |
| 2026-12-27 | Re-statement | BP3 provisions and the BP4 dollar view re-stated at the real-loan LGD (F-BP5-001 closed) |
