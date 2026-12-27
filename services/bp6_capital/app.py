"""BP6 capital service (FastAPI).

For each corporate obligor (given by its BP2 grade, or by its own through-the-cycle and regulatory PD) it
returns the Basel IRB risk weight, capital K, RWA (risk-weighted assets), capital in dollars, the 1-year
expected loss and the point-in-time PD and expected loss in each of the six frozen stress scenarios.
Calculations use the same library functions as the notebooks (src/ccr_model/bp6.py), so results are identical.

Run locally:  uvicorn app:app --app-dir services/bp6_capital --port 8006
"""

import datetime
import hmac
import os
import sys
import time
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field, model_validator

ROOT = Path(os.environ.get("CCR_ROOT", Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(ROOT / "src"))
from ccr_model import bp6  # noqa: E402

MODEL = bp6.load_model(ROOT)
POLICY = bp6.load_policy(ROOT)
if MODEL.get("policy_sha256") != POLICY["criteria_sha256"]:
    raise RuntimeError("capital_model.json was built under a different BP6 policy - re-run BP6_02.")
GRADE_PDS = bp6.load_grade_pds(
    ROOT, MODEL
)  # full-precision PDs from the BP2 master scale (checked against the model)
GRADES = set(GRADE_PDS)
MAX_BATCH = 10_000


class Obligor(BaseModel):
    obligor_id: str = Field(..., min_length=1, max_length=64)
    grade: str | None = Field(None, max_length=8)
    pd_ttc: float | None = Field(None, gt=0.0, lt=1.0)
    pd_reg: float | None = Field(None, gt=0.0, lt=1.0)
    ead: float = Field(..., gt=0)
    lgd: float | None = Field(None, gt=0.0, le=1.0)
    maturity: float | None = Field(None, ge=1.0, le=5.0)
    approach: Literal["airb", "firb"] = "airb"

    @model_validator(mode="after")
    def _grade_or_pd(self):
        if self.grade is None and self.pd_reg is None:
            raise ValueError("give either a grade or pd_reg")
        if self.grade is not None and self.grade not in GRADES:
            raise ValueError(
                f"grade must be one of {sorted(GRADES)} (performing grades in the capital model)"
            )
        return self


class Batch(BaseModel):
    obligors: list[Obligor] = Field(..., min_length=1, max_length=MAX_BATCH)


app = FastAPI(
    title="Corporate Credit RiskIQ - BP6 capital service (Basel IRB and stress scenarios)",
    version="1.0.0",
    default_response_class=JSONResponse,
)


# API key: set CCR_API_KEY in production (requests must send header "X-API-Key"); unset = open, for local runs
# and tests.
# /health and /metrics stay open for container health checks and the Prometheus scraper (restrict them with
# the
# Kubernetes NetworkPolicy in deploy/k8s, not with the key).
API_KEY = os.environ.get("CCR_API_KEY", "")
OPEN_PATHS = {"/health", "/metrics"}
SERVICE = "bp6_capital"
REQUESTS = Counter(
    "ccr_requests_total", "Requests by service, route and status", ["service", "route", "status"]
)
LATENCY = Histogram(
    "ccr_request_seconds",
    "Request latency in seconds",
    ["service", "route"],
    buckets=(0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5),
)


@app.middleware("http")
async def require_api_key(request: Request, call_next):
    t0 = time.perf_counter()
    if API_KEY and request.url.path not in OPEN_PATHS:
        if not hmac.compare_digest(request.headers.get("x-api-key", ""), API_KEY):
            REQUESTS.labels(SERVICE, "unauthorised", "401").inc()
            return JSONResponse({"detail": "missing or invalid API key (header X-API-Key)"}, status_code=401)
    response = await call_next(request)
    route = getattr(request.scope.get("route"), "path", "unmatched")
    if route != "/metrics":
        REQUESTS.labels(SERVICE, route, str(response.status_code)).inc()
        LATENCY.labels(SERVICE, route).observe(time.perf_counter() - t0)
    return response


@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    """Prometheus metrics: request counts, latency histogram and the process metrics of this container."""
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


def _calc(items: list[Obligor]) -> list:
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    res = bp6.obligor_capital(MODEL, [o.model_dump() for o in items], GRADE_PDS)
    for r in res:
        r.update(model_sha256=MODEL["content_sha256"][:16], calculated_utc=now)
    return res


@app.get("/health")
def health() -> dict:
    p = MODEL["parameters"]
    return {
        "status": "ok",
        "model_sha256": MODEL["content_sha256"][:16],
        "policy_sha256": POLICY["criteria_sha256"][:16],
        "grades": sorted(GRADES),
        "lgd_downturn": p["lgd_downturn"],
        "lgd_long_run": p["lgd_long_run"],
        "lgd_firb": p["lgd_firb"],
        "maturity_default": p["maturity_years"],
        "confidence": p["confidence"],
        "fields": list(bp6.SERVICE_FIELDS),
    }


@app.get("/scenarios")
def scenarios() -> dict:
    return {"scenarios": MODEL["scenarios"], "reverse_stress": MODEL["reverse_stress"]}


@app.post("/capital")
def capital(obligor: Obligor) -> dict:
    return _calc([obligor])[0]


@app.post("/capital/batch")
def capital_batch(batch: Batch) -> dict:
    if not batch.obligors:
        raise HTTPException(422, "empty batch")
    return {"results": _calc(batch.obligors), "count": len(batch.obligors)}
