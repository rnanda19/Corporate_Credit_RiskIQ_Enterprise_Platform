"""BP2 rating service (FastAPI): BP1 PD (probability of default) + BP2 master scale = rating grade.

For each obligor it returns the BP1 best-estimate PD, the rating grade (G1 lowest risk .. Gn, D defaulted),
the grade's best-estimate PD and the grade's regulatory PD (with the Margin of Conservatism, for capital
only). The champion comes from BP1_Corporate_PD_Scoring/models/champion.json and the scale from
BP2_Rating_Master_Scale_Calibration/models/master_scale.json; scoring and grading use the same library
functions as the notebooks (src/ccr_model/bp1_side.py and bp2.py), so results are identical.

Run locally:  uvicorn app:app --app-dir services/bp2_rating --port 8001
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
from ccr_model import bp1, bp1_side, bp2  # noqa: E402

CHAMP, MODELS = bp1_side.load_champion(ROOT / "BP1_Corporate_PD_Scoring" / "models")
SCALE = bp2.load_scale(ROOT)
if SCALE.get("bp1_model_fingerprint") != CHAMP.get("pd_sha256"):
    raise RuntimeError("master_scale.json was built for a different BP1 champion - re-run BP2_02.")
FEATS: list = CHAMP["features"]
MAX_BATCH = 10_000
LABELS = [g["label"] for g in SCALE["grades"]]


class Obligor(BaseModel):
    obligor_id: str = Field(..., min_length=1, max_length=64)
    features: dict[str, float | None]
    defaulted: bool = False


class Batch(BaseModel):
    obligors: list[Obligor] = Field(..., min_length=1, max_length=MAX_BATCH)


class PDIn(BaseModel):
    obligor_id: str = Field(..., min_length=1, max_length=64)
    pd: float = Field(..., ge=0.0, le=1.0)


app = FastAPI(
    title="Corporate Credit RiskIQ - BP2 rating service",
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
SERVICE = "bp2_rating"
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


def _grade_records(ids: list, pds: np.ndarray, defaulted: list) -> list:
    r = bp2.apply_scale(pds, SCALE)
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    d_rec = SCALE["grades"][-1]
    out = []
    for i, oid in enumerate(ids):
        if defaulted[i]:
            g, lab, be, rg = d_rec["grade"], "D", 1.0, 1.0
        else:
            g = int(r["grade"][i])
            lab, be, rg = LABELS[g - 1], float(r["grade_pd"][i]), float(r["grade_pd_regulatory"][i])
        out.append(
            {
                "obligor_id": oid,
                "pd_best_estimate": float(pds[i]),
                "grade": g,
                "grade_label": lab,
                "pd_recalibrated": float(r["pd_recalibrated"][i]),
                "grade_pd": be,
                "grade_pd_regulatory": rg,
                "scale": SCALE["name"],
                "scale_sha256": SCALE["scale_sha256"][:16],
                "rated_utc": now,
            }
        )
    return out


def _rate(obligors: list[Obligor]) -> list:
    x = _matrix(obligors)
    pds = bp1.apply_calibration(bp1_side.score_raw(CHAMP, MODELS, x), CHAMP["calibration"])
    return _grade_records([o.obligor_id for o in obligors], pds, [o.defaulted for o in obligors])


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "scale": SCALE["name"],
        "grades": SCALE["n_grades"],
        "estimator": SCALE.get("estimator"),
        "scale_sha256": SCALE["scale_sha256"][:16],
        "bp1_champion": CHAMP["champion"],
        "bp1_fingerprint": CHAMP.get("pd_sha256", "")[:16],
        "policy_sha256": SCALE.get("policy_sha256", "")[:16],
    }


@app.get("/scale")
def scale() -> dict:
    return {"name": SCALE["name"], "edges": SCALE["edges"], "grades": SCALE["grades"]}


@app.post("/rate")
def rate(ob: Obligor) -> dict:
    return _rate([ob])[0]


@app.post("/rate/batch")
def rate_batch(batch: Batch) -> dict:
    return {"results": _rate(batch.obligors), "count": len(batch.obligors)}


@app.post("/rate/pd")
def rate_pd(item: PDIn) -> dict:
    """Grade an externally supplied PD (e.g. a PD from another approved model) on the master scale."""
    return _grade_records([item.obligor_id], np.array([item.pd]), [False])[0]
