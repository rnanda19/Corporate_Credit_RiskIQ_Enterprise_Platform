# BP4 change log

| Date (UTC) | Change | Detail |
|---|---|---|
| 2026-12-21 | Policy frozen | v1.0.0 (a1afaf00a2a339d5...) |
| 2026-12-21 | Model built | lightgbm (content 71a81aa8bb9c6a67...); rebuilt - identical model content to the previous build |
| 2026-12-21 | Validation | VALIDATION FINDINGS - GOVERNANCE DECISION REQUIRED (2 frozen criterion/criteria failed) |
| 2026-12-21 | Governance decision | Accept the early-warning model with conditions - BP4_03 (policy v1.0.0): 8 of 10 frozen criteria met; failed: Capture at the watch list's own volume >= the watch list; Alert share <= 12% in every test year; the test split may not be used to re-fit the model or re-set the cut-offs |
| 2026-12-21 | Fingerprint method | test-access checks moved from the file fingerprint (includes build time and thread count) to the content fingerprint; earlier accesses disclosed in F-BP4-003 |
