# BP6 change log

| Date (UTC) | Change | Detail |
|---|---|---|
| 2026-12-27 | Policy frozen | v1.0.0 (12450d4309f01789...); inputs locked (book, BP3 rho, BP5 LGD, SBA replay z -1.912) |
| 2026-12-27 | Model built | capital and stress model (content 1db0c1f68254aaab...); first build |
| 2026-12-27 | Capital service fix | the service used grade PDs stored to 10 decimals (parity 4.4e-09 failed C10); it now reads the full-precision BP2 master scale (checked against the model); model, scenarios and thresholds unchanged (F-BP6-110 closed) |
| 2026-12-27 | Validation | BP6 MODEL VALIDATED - ALL 10 CRITERIA MET |
| 2026-12-27 | Governance decision | Approve the capital and stress model for capital planning, stress testing and as a pricing input, with quarterly re-runs of the stress test - BP6_03 (policy v1.0.0): 10 of 10 frozen criteria met; back-test on the 2015-2017 defaults without a capital exception; capital service parity 2e-14 |
| 2026-12-27 | Capital plan | F-BP6-004 accepted with conditions (capital plan); F-BP6-007 high-grade watch point opened for monitoring |
