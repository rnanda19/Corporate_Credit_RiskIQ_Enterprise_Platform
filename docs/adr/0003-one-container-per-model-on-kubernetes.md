# 0003 - One stateless container per model, scaled by Kubernetes

- Status: accepted · Date: 2026-12-27

## Context
Models have different load, latency and release cycles. A single monolith would couple their releases and make
per-model rollback impossible.

## Decision
Each scoring model is its own FastAPI service and image with exactly one Uvicorn worker. Scaling is horizontal:
a Kubernetes HorizontalPodAutoscaler (2-10 pods at 65% CPU) per service, a PodDisruptionBudget, a default-deny
NetworkPolicy and a TLS ingress with rate limiting. One process per container keeps Prometheus counters exact.

## Consequences
Five images to build and sign (automated in the release workflow). BP3 has no service: provisions are a batch,
portfolio-level calculation run by the notebooks.
