# Changelog
All notable changes are listed here. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-12-27
### Added
- **Six business problems, 5 notebooks each, plus the executive rollup (34 notebooks):** BP1 corporate PD scoring,
  BP2 rating master scale, BP3 IFRS 9 / CECL expected credit loss, BP4 early warning, BP5 real-loan LGD on SBA 7(a)
  loans, BP6 Basel IRB capital and stress testing.
- **Executive reporting in six formats** (Word, Excel, PowerPoint, PDF, interactive HTML, Power BI pack) for every
  business problem and the rollup, all from one feed - same numbers everywhere.
- **Five FastAPI scoring services** with API keys, Prometheus `/metrics`, Docker images and health checks.
- **Observability:** Prometheus scraping, four alert rules, an 8-panel Grafana dashboard - `docker compose up`.
- **Kubernetes:** Kustomize base and production overlay - Deployments, Services, HPA (2-10 pods),
  PodDisruptionBudgets, default-deny NetworkPolicy, TLS ingress with rate limiting, restricted pod security.
- **MLOps:** MLflow model registry (six models, `champion` / `conditional` aliases from the governance verdicts) and a
  Prefect flow that runs all 34 notebooks in dependency order.
- **AI agents:** Model Context Protocol server with ten read-only tools, a resource and a credit-committee prompt.
- **DevSecOps:** CodeQL, Trivy, pip-audit, SBOM, dependency review, OpenSSF Scorecard, Dependabot, signed release
  images with build provenance, pre-commit hooks with gitleaks.
- **GitHub Pages** portfolio site generated from the rollup feed; Codespaces dev container; issue forms.

### Changed
- Real-loan LGD 55.8% (BP5) adopted in the BP1, BP3 and BP4 reports (decision LGD-ADOPT-2026-12-27).
- Capital plan KPI: CET1 7.00% in the real-loan downturn with the plan (5.31% without).

### Security
- orjson removed from the services (advisories with no fixed release); see SECURITY.md.
