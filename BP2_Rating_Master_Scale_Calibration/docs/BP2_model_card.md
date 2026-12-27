# BP2 model card - CCR-BP2-MS-001

| Item | Value |
|---|---|
| Model | CCR-BP2-MS-001 - C1 Doubling 10-grade with empirical_jeffreys grade PDs |
| Purpose | Bank-style rating master scale: grade and grade PD for every corporate obligor |
| Input | BP1 champion LightGBM (monotone) best-estimate PD (fingerprint cff7ac85256fc10e...) |
| Grades | 10 non-default grades + D; boundaries 0.1%, 0.2%, 0.4%, 0.8%, 1.6%, 3.2%, 6.4%, 12.8%, 25.6% |
| Recalibration layer | none - the frozen v1.2.0 rule compared 3 recalibration layers and kept grading on the BP1 PD directly (best calibrated on development data) |
| Grade PDs | estimator empirical_jeffreys on 2006-2014 (out-of-fold), central tendency = long-run average 0.927%; regulatory = x 1.1277 (Margin of Conservatism) |
| Policy | v1.2.0 (55a334b061cc4173...); history: 1.2.0: remediation of the v1.1.0 findings - adds a monotone recalibration layer before grading (none / logit-linear / isotonic-binned, fitted on development only), candidate C5 with root-2 notches at the low end, and a NEW, stricter criterion: every populated grade PD must lie inside its own PD band (F-BP2-004). No existing threshold changed or lowered. 1.1.0: calibration-first fallback selection. 1.0.0: first freeze. |
| Validation | VALIDATION FINDINGS - GOVERNANCE DECISION REQUIRED (4 frozen criterion/criteria failed); 11 of 15 frozen criteria met on 2015-2017 |
| Test results | 82 defaults vs 86.4 expected; grades rejected at 99%: none; slope 1.320; grade AUC 0.9207 vs 0.9228; max share 36.2% |
| Governance decision | Accept the master scale with conditions (Project owner, 2026-12-20) |
| Open findings | F-BP2-100, F-BP2-101, F-BP2-102, F-BP2-103 |
| Service | services/bp2_rating (FastAPI); p95 12.5 ms; parity with notebook |
| Data | Lombardo et al. (2022) public US listed-company bankruptcy dataset (github.com/sowide/bankruptcy_dataset, CC-BY-4.0) - not bank data; recalibrate on the institution's own book before use |
| Limits | listed companies only; bankruptcy is not the Basel default definition; exposures illustrative |
| Version comparison | v1.1.0 (archived): 11 of 14 criteria, outside band G2, G3, G5, G10, max share 36.2%, slope 1.32 | v1.2.0 (current): 11 of 15 criteria, outside band G2, G3, G5, G10, max share 36.2%, slope 1.32 |

## Master scale

| Grade | PD band | Best-estimate PD | Regulatory PD |
|---|---|---|---|
| G1 | < 0.10% | 0.098% | 0.111% |
| G2 | 0.10%-0.20% | 0.098% | 0.111% |
| G3 | 0.20%-0.40% | 0.169% | 0.191% |
| G4 | 0.40%-0.80% | 0.793% | 0.894% |
| G5 | 0.80%-1.60% | 1.712% | 1.930% |
| G6 | 1.60%-3.20% | 3.166% | 3.571% |
| G7 | 3.20%-6.40% | 5.328% | 6.009% |
| G8 | 6.40%-12.80% | 9.156% | 10.325% |
| G9 | 12.80%-25.60% | 13.118% | 14.793% |
| G10 | >= 25.60% | 15.602% | 17.594% |
| D | defaulted | 100.000% | 100.000% |

## Findings

| ID | Area | Severity | Status | Decision |
|---|---|---|---|---|
| F-BP2-002 | Test independence | Low | Closed - accepted (disclosed) | Accepted and disclosed: no BP2 choice used test outcomes; confirm on the first new out-of-time year (2018 outcomes or the institution's own data) |
| F-BP2-004 | Scale coherence | Medium | Closed - superseded by F-BP2-103 | Superseded by F-BP2-103 (frozen band-coherence criterion, BP2_03) |
| F-BP2-010 | Development preview gate | Low | Closed - superseded by the BP2_03 test findings | Superseded: the binding BP2_03 test-split criteria and their findings (F-BP2-1xx) carry this issue |
| F-BP2-011 | Development preview gate | Low | Closed - superseded by the BP2_03 test findings | Superseded: the binding BP2_03 test-split criteria and their findings (F-BP2-1xx) carry this issue |
| F-BP2-012 | Development preview gate | Low | Closed - superseded by the BP2_03 test findings | Superseded: the binding BP2_03 test-split criteria and their findings (F-BP2-1xx) carry this issue |
| F-BP2-100 | Concentration | Medium | Open - accepted with conditions | Accept the master scale with conditions (Project owner, 2026-12-20). Condition: split the crowded grade into two sub-notches at the first annual review; monitor grade shares quarterly. Threshold not changed. |
| F-BP2-101 | Concentration | Medium | Open - accepted with conditions | Accept the master scale with conditions (Project owner, 2026-12-20). Condition: split the crowded grade into two sub-notches at the first annual review; monitor grade shares quarterly. Threshold not changed. |
| F-BP2-102 | Calibration | High | Open - accepted with conditions | Accept the master scale with conditions (Project owner, 2026-12-20). Condition: recalibrate grade PDs on 2006-2017 (adding the 2015-2017 years) at the first annual review; capital uses the regulatory grade PD (with Margin of Conservatism) meanwhile; monitor the slope quarterly. Threshold not changed. |
| F-BP2-103 | Scale coherence | Medium | Open - accepted with conditions | Accept the master scale with conditions (Project owner, 2026-12-20). Condition: keep the calibrated grade PDs (bands are assignment ranges only); v1.2.0 tested 45 candidates on development data and found that keeping grade PDs inside their bands costs grade-test failures; re-assess at the first annual review. Threshold not changed. |
