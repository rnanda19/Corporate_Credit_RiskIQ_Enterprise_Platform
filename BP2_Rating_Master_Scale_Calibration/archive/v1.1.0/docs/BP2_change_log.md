# BP2 change log

| Date (UTC) | Change | Detail |
|---|---|---|
| 2026-12-12 | Policy frozen | v1.1.0 (60204bb72c31e417...) |
| 2026-12-12 | Policy 1.0.0 -> 1.1.0 | thresholds changed: False. v1.0.0 -> v1.1.0: fallback selection rule only. Evidence (BP2_02 run 2026-12-12, development data only, test split sealed): no (scale, estimator) pair met every eligibility check (every scale breaks the 30% concentration limit: 36.9% of company-years in the 0.10-0.20% PD band for C1). The v1.0.0 fallback ranked on holdout deviance alone and chose C1 + model_mean, which has 3 grades rejected at 99% (G4-G6: 40/49/52 defaults vs 25.5/29.1/33.3 expected), while the Jeffreys estimator has 0 grades rejected on C1, C2 and C3. A scale whose grades fail back-testing would not be approved (Basel CRE36, EBA GL/2017/16), so calibration now comes first. No threshold changed; concentration stays a finding. Approved by the project owner on 2026-12-12 (option A: the practice of large IRB banks). |
| 2026-12-12 | Master scale built | C1 Doubling 10-grade + empirical_jeffreys (79d35e4a2524802c...) |
| 2026-12-12 | Validation | VALIDATION FINDINGS - GOVERNANCE DECISION REQUIRED (3 frozen criterion/criteria failed) |
| 2026-12-20 | Governance decision | Accept the master scale with conditions - BP2_03: 11 of 14 frozen criteria met; failures are concentration (data-driven) and calibration slope; no grade rejected at 99%; the test split may not be re-used to re-fit |
