# BP3 change log

| Date (UTC) | Change | Detail |
|---|---|---|
| 2026-12-20 | Policy 1.0.0 -> 1.1.0 | thresholds changed: False. v1.0.0 -> v1.1.0, before any ECL model was built (only BP3_01 had run, 2026-12-20). Review of the BP3_01 output found that reverting to the Vasicek factor Z = 0 means reverting to the median year, whose point-in-time PD is about half the long-run PD (0.43% vs 0.93% at the long-run average); the historical factors in the dataset sit at Z = +0.11 to -0.93. Year 3 of every lifetime PD would have been understated. Reversion now returns the hazard to the through-the-cycle hazard, as CECL and IFRS 9 intend. No threshold changed. Approved by the project owner on 2026-12-20. |
| 2026-12-20 | Policy frozen | v1.1.0 (b4c779f677e21a5d...) |
| 2026-12-20 | ECL model built | constant_hazard + relative_x2 (49f0e0bdab61c855...) |
| 2026-12-20 | Validation | VALIDATION FINDINGS - GOVERNANCE DECISION REQUIRED (1 frozen criterion/criteria failed) |
| 2026-12-20 | Governance decision | Accept the ECL model with conditions - BP3_03 (policy v1.1.0): 13 of 14 frozen criteria met; failed: Stage-2 share <= 25%; 1-, 2- and 3-year back-tests inside their intervals; the test split may not be used to re-fit |
