# Corporate Credit Risk IQ - Project Structure

| Path | Purpose |
|---|---|
| `raw_datasets/` | Bronze raw data (american_bankruptcy_dataset.csv, dataset_paper/, sba/ - SBA 7(a) files for BP5); read-only, never pushed to GitHub |
| `data/silver`, `data/gold`, `data/features` | Cleaned data, certified Gold dataset, train-fitted feature store |
| `config/` | Shared pipeline config, data contract, data-quality rules, source mappings; `business_problems/` for shared policy references |
| `src/ccr_data/` | Gold data pipeline (built and certified) |
| `src/ccr_model/` | Shared modelling libraries: `bp1.py`, `bp1_side.py` (BP1 PD model), `bp2.py` (BP2 master scale) |
| `src/reporting/` | Shared Word/Excel/PowerPoint/PDF/HTML/Power BI report builder `exec_report.py` (built with BP1_05) |
| `src/runtime/` | nb_runtime.py, temp_monitor.py, temp_sources.py (WARP limits and temperature monitor) |
| `notebooks/00_Platform/` | Notebook 01: Gold dataset build (GOLD CERTIFIED) |
| `BP1_...` to `BP6_...` | One folder per business problem: 5 notebooks (4 build + executive report), config, artifacts, models, reports (word, excel, powerpoint, pdf, html, powerbi, charts), docs, tests |
| `99_Executive_Rollup/` | Final rollup notebook and five-format executive package |
| `governance/`, `reports/`, `artifacts/` | Platform-level governance pack, data-quality reports and summaries from notebook 01 |
| `docs/` | Architecture, decision records (ADRs), master plan and workflow |
| `services/` | Five scoring services (`bp1_scoring`, `bp2_rating`, `bp4_alerts`, `bp5_lgd`, `bp6_capital`) with Dockerfiles |
| `deploy/` | Kubernetes manifests (Kustomize) and observability (Prometheus, Grafana) |
| `agents/`, `mlops/`, `orchestration/` | MCP server for AI agents, MLflow registration, Prefect pipeline flow |
| `tests/`, `.github/` | Tests; CI, security, release, Pages and Scorecard workflows; Dependabot; issue forms |

## Business problems
1. BP1 Corporate PD (Probability of Default) Scoring
2. BP2 Rating Master Scale and Calibration
3. BP3 IFRS 9 / CECL Expected Credit Loss
4. BP4 Corporate Early Warning System
5. BP5 Real-Loan Loss Calibration (SBA 7(a) loans, data.sba.gov) - LGD and EAD from real charge-offs
6. BP6 Capital and Stress Testing

Total notebooks: 3 platform + 6 x 5 business-problem notebooks + 1 executive rollup = 34.

## Status (27 Dec 2026)
All six business problems and the executive rollup are complete: 66 of 73 frozen criteria met, 3 models validated
(BP1, BP5, BP6) and 3 accepted with conditions (BP2, BP3, BP4). See README.md for results and docs/ARCHITECTURE.md for
the platform (Kubernetes, observability, MLflow, Prefect, MCP agents, DevSecOps).
