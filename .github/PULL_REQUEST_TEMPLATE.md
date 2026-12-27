## What and why
<!-- One paragraph: the change and the business reason. Link the issue: Closes #123 -->

## Type
- [ ] Feature  - [ ] Fix  - [ ] Model change (policy, features, champion)  - [ ] Infrastructure  - [ ] Docs

## Checks
- [ ] `make check` passes locally (lint, tests, notebook syntax)
- [ ] Tests added or updated
- [ ] No data files, identifiers or secrets added
- [ ] Reports re-generated if any reported number changed (same numbers in all six formats)

## Model changes only
- [ ] Validation notebook `BP*_03` re-run; frozen criteria unchanged (never lowered)
- [ ] Entry added to `governance/policy_change_log.csv`
- [ ] Model card and rollup feed updated
