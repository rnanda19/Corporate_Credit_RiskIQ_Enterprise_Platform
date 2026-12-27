# BP6 model card - CCR-BP6-CAP-001

| Item | Value |
|---|---|
| Model | CCR-BP6-CAP-001 - Basel IRB credit-risk capital and Vasicek stress testing of the corporate book, with a reverse stress test |
| Purpose | capital planning (ICAAP), CET1 buffer under stress, pricing capital charge, foundation vs advanced IRB choice |
| Data | BP1-BP4: Lombardo et al. (2022) US listed-company bankruptcy dataset (github.com/sowide/bankruptcy_dataset, CC-BY-4.0) - public data, not bank data; LGD from BP5 on SBA 7(a) FOIA loans (data.sba.gov, public domain). Book 2015-2017: 3,168 performing companies per year on average |
| Method | CRE31 corporate formula (99.9%, PD floor 0.05%, maturity 2.5 years); stress = Vasicek conditional PD with BP3 rho 0.1955; RWA migrates with the scenario factor; losses above the 1-year expected loss reduce CET1 |
| Assumptions | equal exposure $10.0M per company; starting CET1 12% of RWA; trigger 7.0%; cost of equity 12% |
| Policy | v1.0.0 (12450d4309f01789...) |
| Validation | BP6 MODEL VALIDATED - ALL 10 CRITERIA MET |
| Capital (average book) | exposure $31.68B; advanced-IRB RWA $26.75B; capital K $2.14B; expected loss $160.7M |
| Stress | severe CET1 9.67%; SBA replay 5.31%; Basel 99.9% year 2.21% |
| Reverse stress | z* -1.458; Phi 7.24% per year (about 1 in 14) |
| Back-test | 2015: 32 vs 33.5 expected; 2016: 29 vs 28.0 expected; 2017: 21 vs 24.8 expected |
| Monte Carlo | max gap to the closed form 0.48% (infinite granularity) / 0.67% (individual defaults) |
| Service | services/bp6_capital (FastAPI, port 8006): p95 8.19 ms; parity 2e-14 |
| Governance decision | Approve the capital and stress model for capital planning, stress testing and as a pricing input, with quarterly re-runs of the stress test (Model developer (decision delegated by the project owner, 2026-12-11), 2026-12-27) |
| Open findings | F-BP6-004, F-BP6-007 |
| Fingerprints | model content 1db0c1f68254aaab...; book 9d054ebecc62c6cb...; BP5 LGD content 0ec54b090d09af28... |
| Limits | illustrative exposure and capital base; bankruptcy default (stricter than Basel); SBA small-business LGD used as a proxy for listed corporates; single-factor model (no sector concentration); no pre-provision profit |

## Findings

| ID | Area | Severity | Status | Decision |
|---|---|---|---|---|
| F-BP6-001 | Exposure and capital base | Low | Closed - accepted (disclosed) | disclosed in every report; capital ratios and the reverse stress depend on the capital base |
| F-BP6-002 | Default definition | Low | Closed - accepted (disclosed) | disclosed; re-build on the institution's Basel default history before use |
| F-BP6-003 | Regulatory scope | Low | Closed - accepted (disclosed) | foundation and advanced IRB both reported; choose by company size in use |
| F-BP6-004 | Capital adequacy (business result) | Medium | Open - accepted with conditions (capital plan) | Approve the capital and stress model for capital planning, stress testing and as a pricing input, with quarterly re-runs of the stress test (2026-12-27). Capital plan: hold CET1 of $4.05B (15.2% of RWA, +$843.1M) or combine a 50% run-down of G6-G10 with a $376.8M top-up; re-run the stress test quarterly. Threshold not changed. |
| F-BP6-005 | Reverse-stress probability | Low | Closed - accepted (disclosed) | the frozen Phi(z*) is the reported figure; the history figure is a disclosure only |
| F-BP6-007 | PD calibration of the weakest grades (BP2 watch point) | Medium | Open - monitoring | no change to the frozen BP2 scale or BP6 model; quarterly monitoring of grade-level default rates; trigger a BP2 recalibration review if the pooled G9-G10 gap persists for two further years |
| F-BP6-110 | Operations | Medium | Closed - criterion met on re-run | Root cause: the service used the grade PDs stored in the capital model (rounded to 10 decimals) while the notebook used the full-precision BP2 master scale; fixed 2026-12-27 - the service reads the BP2 master scale (checked against the model within 1e-9). No change to the model, scenarios or threshold. |
