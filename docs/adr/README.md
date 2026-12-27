# Architecture decision records

Short records of the decisions that shape the platform ([MADR](https://adr.github.io/madr/) format). A decision is
never edited after it is accepted; a new record supersedes it.

| ADR | Decision | Status |
|---|---|---|
| [0001](0001-frozen-thresholds-and-sealed-test-split.md) | Freeze validation thresholds before modelling; seal the out-of-time test split | Accepted |
| [0002](0002-one-feed-six-report-formats.md) | One report feed per business problem drives all six report formats | Accepted |
| [0003](0003-one-container-per-model-on-kubernetes.md) | One stateless container per model, scaled by Kubernetes | Accepted |
| [0004](0004-ai-agents-through-governed-apis.md) | AI agents use the governed APIs through MCP, read-only | Accepted |
| [0005](0005-registry-aliases-follow-governance.md) | MLflow aliases follow the governance verdict, never the metrics alone | Accepted |
| [0006](0006-remove-dependencies-with-unfixed-advisories.md) | Remove a dependency with unfixed, reachable advisories rather than accept it | Accepted |
