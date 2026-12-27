# Contributing

## Setup
```bash
git clone https://github.com/rnanda19/Corporate_Credit_RiskIQ_Enterprise_Platform.git
cd Corporate_Credit_RiskIQ_Enterprise_Platform
make dev          # tools, operations layer, pre-commit hooks
make check        # lint + tests + notebook syntax, exactly as CI
```
Or open the repository in **GitHub Codespaces** - the dev container installs everything.

## Rules that keep the models trustworthy
1. **Thresholds are frozen before modelling and never lowered.** A change to any policy file (`BP*/config/*_policy.json`)
   needs a governance finding and an entry in `governance/policy_change_log.csv`.
2. **Same truth everywhere.** Every number in Word, Excel, PowerPoint, PDF, HTML and Power BI comes from one report feed
   per business problem. Never type a figure into a report by hand.
3. **No data in git.** Raw files stay in `raw_datasets/` (ignored); derived data is rebuilt by the notebooks.
4. **No identifiers** of companies or loans in reports, logs or issues.
5. **Tests with every change** to `src/`, `services/`, `agents/`, `mlops/` or `orchestration/`.

## Workflow
- Branch from `main`: `feat/...`, `fix/...`, `model/...` (model changes), `docs/...`.
- Commits follow [Conventional Commits](https://www.conventionalcommits.org): `feat(bp3): add CECL vintage view`.
- Open a pull request with the template; CI, security and the Kubernetes validation must be green.
- Model changes also need the validation notebook (`BP*_03`) re-run and its report attached.
