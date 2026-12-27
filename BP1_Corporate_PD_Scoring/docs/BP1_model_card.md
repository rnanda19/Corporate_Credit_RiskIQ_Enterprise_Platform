# Model Card - CCR-BP1-PD-001: Corporate 1-year PD (probability of default)

| Item | Value |
|---|---|
| Champion | LightGBM (monotone) (members: LightGBM (monotone)) |
| Purpose | 1-year PD for US listed companies, scored on statement availability |
| Uses | credit approval, limits, pricing, rating grades (BP2), early warning (BP4), ECL (BP3), capital (BP6) |
| Not for | private SMEs (small and medium-sized enterprises) without market value, retail, sovereigns, banks |
| Data | Lombardo et al. (2022) US bankruptcy panel, Gold data version dv_e8e2f1a8a5bf; train 1999-2011, validation 2012-2014, test 2015-2017 |
| Policy | v1.2.0 frozen before training (SHA-256 77ed8ed59a3d0ad3...) |
| Features | 30, all 15 policy risk directions enforced (monotone) |
| Cross-validated AUC | 0.8897 (sd 0.0376, 4 rolling folds 2006-2014) |
| Test AUC (2015-2017) | 0.9228 (95% 0.8920-0.9477) vs Altman Z 0.7944; uplift +0.1284 (95% +0.0906 to +0.1657) |
| Test calibration | 82 observed vs 83.8 expected defaults (95% 66.7-101.0) |
| PD layers | best estimate (mean 0.882% on test) for accuracy and IFRS 9 / CECL; regulatory with Margin of Conservatism (mean 0.996%) for capital only |
| Stability | PSI (Population Stability Index) train to test 0.0123 |
| Explainability | up to 4 risk-increasing reason codes per score (SHAP-type contributions) |
| Service | FastAPI, p95 latency 12.9 ms; service PD = notebook PD |
| Validation | VALIDATED - ALL FROZEN CRITERIA MET ON THE TEST SPLIT |
| Open findings | F-BP1-002 |

## Limitations
- Trained on US listed companies 1999-2017; 1999-2001 defaults under-captured in the source data (excluded from the central tendency).
- `years_in_panel` should be replaced by years since listing or years as client in production (finding F-BP1-003).
- Smallest companies (size quintile 1) show the lowest segment AUC; monitor small-company lending.
- Values in this card are aligned to SR 26-2 / OCC 2026-13 and PRA SS1/23 principles; not a regulatory approval.

## Monitoring
Quarterly: PSI of PD and top features, AUC and default count vs expected by grade (BP2), reason-code mix; trigger review
if PSI > 0.1 on any feature group or observed defaults fall outside the 95% interval.
