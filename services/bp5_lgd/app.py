"""BP5 LGD (loss given default) service (FastAPI).

For each SBA-style business loan it returns the long-run LGD, the downturn LGD (long-run plus the
evaluation-segment add-on), the evaluation segment, the expected loss given default in dollars and the top
three drivers pushing the LGD up. LGD is measured on the approved amount (EAD = full commitment), so expected
loss given default = approved amount x LGD. Scoring uses the same library functions as the notebooks
(src/ccr_model/bp5.py), so results are identical.

Run locally:  uvicorn app:app --app-dir services/bp5_lgd --port 8005
"""

import datetime
import hmac
import os
import sys
import time
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field

ROOT = Path(os.environ.get("CCR_ROOT", Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(ROOT / "src"))
from ccr_model import bp5  # noqa: E402

MODEL = bp5.load_model(ROOT)
POLICY = bp5.load_policy(ROOT)
if MODEL.get("policy_sha256") != POLICY["criteria_sha256"]:
    raise RuntimeError("lgd_model.json was built under a different BP5 policy - re-run BP5_02.")
MAX_BATCH = 10_000
SINGLE_THREADS = 1  # one loan: a single thread avoids thread start-up cost (BP5_04); batches use all threads


class Loan(BaseModel):
    loan_id: str = Field(..., min_length=1, max_length=64)
    gross_approval: float = Field(..., gt=0)
    term_months: float | None = Field(None, gt=0)
    guaranteed_share: float = Field(..., ge=0.0, le=1.0)
    interest_rate: float | None = Field(None, ge=0.0, le=40.0)
    variable_rate: Literal[0, 1] = 0
    collateral: Literal["Y", "N", "Unknown"] = "Unknown"
    revolver: Literal[0, 1] = 0
    franchise: Literal[0, 1] = 0
    jobs: float | None = Field(None, ge=0)
    business_type: str = "UNKNOWN"
    sector: str = "Unknown"
    business_age: str = "Unknown"
    processing_method: str = "Unknown"
    region: str = "Unknown"


class Batch(BaseModel):
    loans: list[Loan] = Field(..., min_length=1, max_length=MAX_BATCH)


app = FastAPI(
    title="Corporate Credit RiskIQ - BP5 LGD service (SBA 7(a) real-loan calibration)",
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
SERVICE = "bp5_lgd"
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


def _score(loans: list[Loan], threads: int | None = None) -> list:
    d = bp5.loan_frame([ln.model_dump(exclude={"loan_id"}) for ln in loans])
    lr = bp5.predict(MODEL, d, threads=threads)
    dt = bp5.downturn_lgd(MODEL, d, lr)
    why = bp5.reason_codes(MODEL, d, threads=threads)
    seg = (d.size_band + " | " + d.term_band).tolist()
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    return [
        {
            "loan_id": ln.loan_id,
            "lgd_long_run": float(lr[i]),
            "lgd_downturn": float(dt[i]),
            "evaluation_segment": seg[i],
            "loss_given_default_usd": float(ln.gross_approval * lr[i]),
            "drivers_up": why[i],
            "model_sha256": MODEL["content_sha256"][:16],
            "scored_utc": now,
        }
        for i, ln in enumerate(loans)
    ]


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "model": MODEL["type"],
        "model_sha256": MODEL["content_sha256"][:16],
        "policy_sha256": POLICY["criteria_sha256"][:16],
        "lgd_definition": MODEL["lgd_definition"],
        "downturn_years": MODEL["downturn_addon"]["years"],
        "fields": list(bp5.REQUEST_FIELDS),
    }


@app.post("/lgd")
def lgd(loan: Loan) -> dict:
    return _score([loan], threads=SINGLE_THREADS)[0]


@app.post("/lgd/batch")
def lgd_batch(batch: Batch) -> dict:
    return {"results": _score(batch.loans), "count": len(batch.loans)}
