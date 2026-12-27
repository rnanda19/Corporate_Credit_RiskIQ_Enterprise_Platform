"""BP4 early-warning alert service (FastAPI).

For each performing obligor it returns the early-warning score, the alert tier (Red / Amber / Watch / None),
the review action for that tier and the top three signals behind the score. Inputs are the BP1 PD and the BP2
grade now and one year earlier plus the yearly ratio fields; the signals, the score, the tier and the reason
codes are computed with the same library functions as the notebooks (src/ccr_model/bp4.py), so the results are
identical.

Run locally:  uvicorn app:app --app-dir services/bp4_alerts --port 8004
"""

import datetime
import hmac
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field

ROOT = Path(os.environ.get("CCR_ROOT", Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(ROOT / "src"))
from ccr_model import bp4  # noqa: E402

MODEL = bp4.load_model(ROOT)
POLICY = bp4.load_policy(ROOT)
if MODEL.get("policy_sha256") != POLICY["criteria_sha256"]:
    raise RuntimeError("ews_model.json was built under a different BP4 policy - re-run BP4_02.")
RAW = bp4.raw_columns()
ACTIONS = POLICY["criteria"]["alerts"]["tier_actions"]
MAX_BATCH = 10_000


class Obligor(BaseModel):
    obligor_id: str = Field(..., min_length=1, max_length=64)
    pd: float = Field(..., ge=0.0, le=1.0)
    pd_prev: float | None = Field(None, ge=0.0, le=1.0)
    grade: int = Field(..., ge=1)
    grade_prev: int | None = Field(None, ge=1)
    ratios: dict[str, float | None]


class Batch(BaseModel):
    obligors: list[Obligor] = Field(..., min_length=1, max_length=MAX_BATCH)


app = FastAPI(
    title="Corporate Credit RiskIQ - BP4 early-warning alert service",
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
SERVICE = "bp4_alerts"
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


def _frame(obligors: list[Obligor]) -> pd.DataFrame:
    rows = []
    for ob in obligors:
        missing = [c for c in RAW if c not in ob.ratios]
        if missing:
            raise HTTPException(
                status_code=422, detail={"obligor_id": ob.obligor_id, "missing_ratios": missing}
            )
        r = {c: (np.nan if ob.ratios[c] is None else float(ob.ratios[c])) for c in RAW}
        r.update(
            pd=ob.pd,
            pd_prev=np.nan if ob.pd_prev is None else ob.pd_prev,
            grade=float(ob.grade),
            grade_prev=np.nan if ob.grade_prev is None else float(ob.grade_prev),
        )
        rows.append(r)
    return pd.DataFrame(rows)


def _alerts(obligors: list[Obligor]) -> list:
    X = bp4.build_signals(_frame(obligors))[MODEL["features"]]
    s = bp4.score_candidate(MODEL, X)
    t = bp4.assign_tier(s, MODEL["tier_cutoffs"])
    why = bp4.reason_codes(MODEL, X)
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    return [
        {
            "obligor_id": ob.obligor_id,
            "score": float(s[i]),
            "tier": str(t[i]),
            "action": ACTIONS.get(str(t[i]), "no action - routine monitoring"),
            "on_watch_list": ob.grade >= MODEL["watch_entry_grade"],
            "reasons": why[i],
            "model_sha256": MODEL["model_sha256"][:16],
            "scored_utc": now,
        }
        for i, ob in enumerate(obligors)
    ]


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "model": MODEL["champion"],
        "model_sha256": MODEL["model_sha256"][:16],
        "policy_sha256": POLICY["criteria_sha256"][:16],
        "tier_cutoffs": MODEL["tier_cutoffs"],
        "watch_entry_grade": MODEL["watch_entry_grade"],
        "required_ratios": RAW,
    }


@app.post("/alert")
def alert(ob: Obligor) -> dict:
    return _alerts([ob])[0]


@app.post("/alert/batch")
def alert_batch(batch: Batch) -> dict:
    return {"results": _alerts(batch.obligors), "count": len(batch.obligors)}
