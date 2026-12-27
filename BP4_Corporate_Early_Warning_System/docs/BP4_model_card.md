# BP4 model card - CCR-BP4-EWS-001

| Item | Value |
|---|---|
| Model | CCR-BP4-EWS-001 - Corporate Early Warning System (Red / Amber / Watch deterioration alerts) |
| Purpose | flag performing companies whose credit is deteriorating early enough for a credit review, alongside the BP2 watch list |
| Inputs | BP1 PD and BP2 grade now and one year earlier (scale C1 Doubling 10-grade); year-on-year ratio changes; drift from own history; 19 signals |
| Champion | lightgbm (monotone: each signal can only raise the score in its bad direction), chosen on expanding time folds 2010-2014 by the frozen BP4_01 rules |
| Tiers | Red 2% of the development book, score >= 0.0705 - credit review within 10 business days; limit freeze pending review; Amber 3% of the development book, score >= 0.0328 - credit review within 30 days; covenant and collateral check; Watch 5% of the development book, score >= 0.0161 - enhanced monitoring; review at the next quarterly watch-list committee |
| Policy | v1.0.0 (a1afaf00a2a339d5...); 1.0.0: first freeze. |
| Validation | VALIDATION FINDINGS - GOVERNANCE DECISION REQUIRED (2 frozen criterion/criteria failed); 8 of 10 frozen criteria met on 2015-2017 |
| Test results | 13.4% alerted catch 78.0% of next-year defaults; lift 23.1 (14.3-42.5); outside the watch list lift 9.6; second-year defaults caught 66.0% vs watch list 59.6% |
| Tier default rates | Red 12.26%; Amber 3.87%; Watch 2.69%; None 0.22% |
| Stability | score PSI 0.027; alert share by year 2015 15.5%, 2016 13.2%, 2017 11.1% |
| Service | services/bp4_alerts (FastAPI); p95 33.5 ms; parity 0.0e+00 |
| Governance decision | Accept the early-warning model with conditions (Model developer (decision delegated by the project owner, 2026-12-11), 2026-12-21) |
| Open findings | F-BP4-100, F-BP4-101 |
| Fingerprints | model file 44c9fcce10eca6ef...; content 71a81aa8bb9c6a67... (independent of build time and thread count) |
| Data | Lombardo et al. (2022) public US listed-company bankruptcy dataset (github.com/sowide/bankruptcy_dataset, CC-BY-4.0) - not bank data; re-build on the institution's own book before use |
| Limits | yearly statements only (no payment, overdraft, covenant or news signals); bankruptcy is not the Basel default definition; alert volume rises in stress years; review hours, exposure and LGD are ASSUMPTIONS |

## Findings

| ID | Area | Severity | Status | Decision |
|---|---|---|---|---|
| F-BP4-002 | Test independence | Low | Closed - accepted (disclosed) | Accepted and disclosed: the BP2 watch-list benchmark on these rows was already known; the alert results are new evidence |
| F-BP4-003 | Test integrity | Low | Closed - accepted (disclosed) | Disclosed: the model was not changed after seeing test results; the content fingerprint is logged from now on |
| F-BP4-100 | Value added | Medium | Open - accepted with conditions | Accept the early-warning model with conditions (2026-12-21). Condition: run the alerts alongside the BP2 watch list (review the union of both lists), never instead of it; the grade stays the primary list for next-year defaults and the alerts add earlier and wider warning. Threshold not changed. |
| F-BP4-101 | Alert volume | Medium | Open - accepted with conditions | Accept the early-warning model with conditions (2026-12-21). Condition: size credit-review capacity for the peak year, not the average; keep Red and Amber within their review times and move Watch reviews to the quarterly committee when volume exceeds the plan; re-set the cut-offs at the first annual review on development data extended with the new years. Threshold not changed. |
