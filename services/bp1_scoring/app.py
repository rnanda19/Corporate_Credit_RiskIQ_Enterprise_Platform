"""BP1 Corporate PD scoring service (FastAPI).

Scores US listed companies with the validated BP1 champion. For each obligor it returns:
  - pd_best_estimate : calibrated 1-year PD (probability of default), unbiased - IFRS 9 / CECL, accuracy tests
  - pd_regulatory    : best estimate + Margin of Conservatism - regulatory capital only
  - reason_codes     : up to 4 features that most increase risk (SHAP-type log-odds contributions)
The model, calibration and feature list come from BP1_Corporate_PD_Scoring/models/champion.json; scoring uses
the same library functions as the notebooks (src/ccr_model/bp1_side.py), so the PDs are identical.

Run locally:  uvicorn app:app --app-dir services/bp1_scoring --port 8000
"""

import datetime
import hmac
import os
import sys
import time
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field

ROOT = Path(os.environ.get("CCR_ROOT", Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(ROOT / "src"))
from ccr_model import bp1, bp1_side  # noqa: E402

MODELS_DIR = ROOT / "BP1_Corporate_PD_Scoring" / "models"
CHAMP, MODELS = bp1_side.load_champion(MODELS_DIR)
FEATS: list = CHAMP["features"]
MAX_BATCH = 10_000


class Obligor(BaseModel):
    obligor_id: str = Field(..., min_length=1, max_length=64)
    features: dict[str, float | None]


class Batch(BaseModel):
    obligors: list[Obligor] = Field(..., min_length=1, max_length=MAX_BATCH)


app = FastAPI(
    title="Corporate Credit RiskIQ - BP1 PD scoring", version="1.0.0", default_response_class=JSONResponse
)


# API key: set CCR_API_KEY in production (requests must send header "X-API-Key"); unset = open, for local runs
# and tests.
# /health and /metrics stay open for container health checks and the Prometheus scraper (restrict them with
# the
# Kubernetes NetworkPolicy in deploy/k8s, not with the key).
API_KEY = os.environ.get("CCR_API_KEY", "")
OPEN_PATHS = {"/health", "/metrics"}
SERVICE = "bp1_scoring"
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


def _matrix(obligors: list[Obligor]) -> np.ndarray:
    """Feature matrix in the champion's feature order. debt_to_ebitda_pos is derived from debt_to_ebitda and
    ebitda when not supplied (same rule as the notebooks). Null values are allowed (scored as missing); an
    absent required feature is rejected with HTTP 422; extra keys are ignored."""
    x = np.full((len(obligors), len(FEATS)), np.nan, dtype=np.float32)
    for i, ob in enumerate(obligors):
        f = dict(ob.features)
        if (
            "debt_to_ebitda_pos" in FEATS
            and "debt_to_ebitda_pos" not in f
            and {"debt_to_ebitda", "ebitda"} <= set(f)
        ):
            dte, eb = f.get("debt_to_ebitda"), f.get("ebitda")
            f["debt_to_ebitda_pos"] = dte if (dte is not None and eb is not None and eb > 0) else None
        missing = [c for c in FEATS if c not in f]
        if missing:
            raise HTTPException(
                status_code=422, detail={"obligor_id": ob.obligor_id, "missing_features": missing}
            )
        for j, c in enumerate(FEATS):
            v = f[c]
            x[i, j] = np.nan if v is None else v
    return x


def _score(obligors: list[Obligor]) -> list[dict]:
    x = _matrix(obligors)
    raw = bp1_side.score_raw(CHAMP, MODELS, x)  # one model pass, two calibrations (WARP)
    pd_be = bp1.apply_calibration(raw, CHAMP["calibration"])
    pd_reg = bp1.apply_calibration(raw, CHAMP["calibration_regulatory"])
    codes = bp1_side.reason_codes(bp1_side.contributions(CHAMP, MODELS, x), FEATS)
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    return [
        {
            "obligor_id": ob.obligor_id,
            "pd_best_estimate": float(pd_be[i]),
            "pd_regulatory": float(pd_reg[i]),
            "reason_codes": codes[i],
            "model_id": CHAMP.get("model_id"),
            "champion": CHAMP["champion"],
            "policy_sha256": CHAMP["policy_sha256"][:16],
            "scored_utc": now,
        }
        for i, ob in enumerate(obligors)
    ]


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "model_id": CHAMP.get("model_id"),
        "champion": CHAMP["champion"],
        "members": CHAMP["members"],
        "features": len(FEATS),
        "policy_sha256": CHAMP["policy_sha256"][:16],
        "data_version": CHAMP["data_version"],
        "pd_fingerprint": CHAMP.get("pd_sha256", "")[:16],
    }


@app.get("/features")
def features() -> dict:
    return {"features": FEATS, "monotone_constraints": CHAMP.get("monotone_constraints", {})}


@app.post("/score")
def score(ob: Obligor) -> dict:
    return _score([ob])[0]


@app.post("/score/batch")
def score_batch(batch: Batch) -> dict:
    return {"results": _score(batch.obligors), "count": len(batch.obligors)}
