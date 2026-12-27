# 0001 - Freeze validation thresholds before modelling; seal the out-of-time test split

- Status: accepted · Date: 2026-12-11 · Deciders: model developer (decision delegated by the project owner)

## Context
Model-risk guidance (SR 26-2 in the US, PRA SS1/23 in the UK) expects performance criteria to be set independently of
the results. Thresholds chosen after seeing results make every model look validated.

## Decision
Notebook `01` of every business problem writes a policy file with all acceptance criteria and its SHA-256 hash before
any model is trained. The out-of-time test split (2015-2017) is sealed: every opening is written to an access log.
Downstream notebooks refuse to run if the policy hash changes without a logged re-freeze in
`governance/policy_change_log.csv`. Thresholds are never lowered to close a finding.

## Consequences
Three models are "accepted with conditions" instead of "validated" (66 of 73 criteria met), and the shortfalls are
visible as findings with owners and due dates. That honesty is the point: reviewers can trust the passes.
