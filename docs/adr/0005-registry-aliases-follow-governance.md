# 0005 - MLflow aliases follow the governance verdict, never the metrics alone

- Status: accepted · Date: 2026-12-27

## Context
A registry that promotes the "best AUC" model bypasses validation and findings.

## Decision
`mlops/register_models.py` registers each model from its rollup feed. The alias is `champion` only when the governance
verdict is validated; otherwise `conditional`. Policy, data and content hashes are logged as parameters, the verdict
as tags, the model files as artifacts. The script re-estimates nothing.

## Consequences
BP1, BP5 and BP6 are `champion`; BP2, BP3 and BP4 are `conditional` until their findings close.
