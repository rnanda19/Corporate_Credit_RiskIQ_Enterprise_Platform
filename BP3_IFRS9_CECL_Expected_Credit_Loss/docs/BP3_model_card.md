# BP3 model card - CCR-BP3-ECL-001

| Item | Value |
|---|---|
| Model | CCR-BP3-ECL-001 - Corporate Expected Credit Loss Engine (IFRS 9 staging and ECL; CECL lifetime loss) |
| Purpose | Loan-loss provision per exposure: stage 1 12-month ECL, stage 2 lifetime ECL (IFRS 9); lifetime ECL for all (CECL) |
| Inputs | BP2 grade and grade PD (scale C1 Doubling 10-grade, 79d35e4a2524802c...); BP1 PD model behind it |
| Term structure | constant_hazard - cum(g,h) = 1 - (1 - PD_g)^h: the BP2 grade PD every year, no migration (simplest benchmark) |
| Scenarios | upside Z=-0.32 weight 15%; baseline Z=-0.54 weight 50%; downside Z=-0.72 weight 25%; severe Z=-0.93 weight 10%. scenario hazard (Vasicek point-in-time hazard at the scenario factor) for the reasonable-and-supportable period (2 years), then straight-line reversion of the hazard to the through-the-cycle hazard over 1 year (CECL ASC 326-20-30-9 reversion to historical loss information; IFRS 9 B5.5.50) |
| SICR rule | relative_x2 - through-the-cycle lifetime (3-year) PD now >= 2 x at origination AND at least +0.5 pp; backstop G6; low-credit-risk exemption G1-G3 |
| Assumptions | LGD 40%, exposure $10.0M per company-year, EIR 6%, remaining life 3 years (ASSUMPTIONS) |
| Policy | v1.1.0 (b4c779f677e21a5d...); history: 1.1.0: scenario reversion now returns the hazard to the through-the-cycle hazard (the long-run average loss rate) instead of the Vasicek factor 0, which is the median year (about half the long-run PD); SICR and back-test wording made explicit (through-the-cycle term structure). No threshold changed. 1.0.0: first freeze. |
| Validation | VALIDATION FINDINGS - GOVERNANCE DECISION REQUIRED (1 frozen criterion/criteria failed); 13 of 14 frozen criteria met on 2015-2017 |
| Back-tests | 1y 82 vs 86.4 (46.9-125.9); 2y 108 vs 120.0 (74.5-165.4); 3y 79 vs 95.2 (55.8-134.5) |
| Staging | stage-2 share 30.5%; defaults caught 91.5%; stage-2 default rate 24.5x stage 1 |
| Provision | average reporting date: IFRS 9 $316.9M (1.00%), CECL $369.6M (1.17%) on $31.68B |
| Governance decision | Accept the ECL model with conditions (Model developer (decision delegated by the project owner, 2026-12-11), 2026-12-20) |
| Open findings | F-BP3-100 |
| Engine | src/ccr_model/bp3.py ecl_engine; 0.006s for the book; parity 0.0e+00 |
| Data | Lombardo et al. (2022) public US listed-company bankruptcy dataset (github.com/sowide/bankruptcy_dataset, CC-BY-4.0) - not bank data; recalibrate on the institution's own book before use |
| Limits | bankruptcy is not the Basel default definition; no payment data (no 30-days-past-due backstop); LGD and exposure assumed; 3-year remaining life; one realised path cannot validate scenario weights |

## Findings

| ID | Area | Severity | Status | Decision |
|---|---|---|---|---|
| F-BP3-002 | Test independence | Low | Closed - accepted (disclosed) | Accepted and disclosed: the 1-year back-test repeats a known result; the 2- and 3-year back-tests are new evidence |
| F-BP3-100 | Staging | Medium | Open - accepted with conditions | Accept the ECL model with conditions (2026-12-20). Condition: keep the SICR rule (it catches the large majority of next-year defaults at a stage-2 default rate many times stage 1); report the stage-2 share quarterly with the stage-transfer bridge; review the threshold and the low-credit-risk exemption at the first annual review. Threshold not changed. |
