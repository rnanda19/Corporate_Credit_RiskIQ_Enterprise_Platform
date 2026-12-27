# 0006 - Remove a dependency with unfixed, reachable advisories rather than accept it

- Status: accepted · Date: 2026-12-27

## Context
pip-audit reported four advisories in orjson 3.13.0 (heap corruption in `dumps`, key-hash collision in `loads`) with
no fixed release. orjson served API responses that include request data, so the flaws were reachable.

## Decision
The services answer with FastAPI's standard JSON response; orjson is removed from every service image. Advisories that
are not reachable (lightgbm model parsing, pillow ImageMath) are accepted by name with a written reason in SECURITY.md
and re-checked at every Dependabot run.

## Consequences
Response serialisation is marginally slower, but payloads are small: measured after the change on the cloud test machine (300 requests each), p95 latency was 4.1 ms for BP1, 31.5 ms for BP5 and 5.0 ms for BP6, inside the 50 ms objective. orjson returns
when a fixed version is released.
