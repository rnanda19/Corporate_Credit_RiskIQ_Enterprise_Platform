# 0004 - AI agents use the governed APIs through MCP, read-only

- Status: accepted · Date: 2026-12-27

## Context
Banks want AI assistants that can answer "what is this obligor's PD and capital?" without creating an ungoverned,
unlogged path to the models.

## Decision
An MCP (Model Context Protocol) server exposes ten tools. Scoring tools are thin, typed calls to the deployed services
with the API key, so agent traffic is authenticated, validated, rate-limited and counted in Prometheus like any other
client. Portfolio tools read the validated rollup feeds. Every tool is annotated read-only; none can approve, write or
change a model, a threshold or a decision. Server instructions tell the agent to quote model ids and governance status
and never present a score as a credit decision.

## Consequences
Agents can only see what the services and feeds already publish. A new agent capability means a new reviewed tool.
