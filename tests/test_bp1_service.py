"""Tests for the BP1 scoring service (services/bp1_scoring/app.py) against a small temporary champion."""

import importlib.util
import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
from ccr_model import bp1, bp1_side  # noqa: E402

FEATS = ["a", "b", "debt_to_ebitda_pos"]


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from fastapi.testclient import TestClient

    root = tmp_path_factory.mktemp("proj")
    md = root / "BP1_Corporate_PD_Scoring" / "models"
    md.mkdir(parents=True)
    rng = np.random.default_rng(0)
    x = rng.normal(size=(3000, 3)).astype(np.float32)
    y = (rng.random(3000) < 1 / (1 + np.exp(-(-3 + 1.5 * x[:, 0])))).astype(int)
    spec = {"params": {"objective": "binary", "verbosity": -1}, "rounds": 20}
    m = bp1_side.refit_job("LightGBM (monotone)", spec, x, y, FEATS, [1, 0, 1], 1)
    joblib.dump(m, md / "final_lightgbm.joblib")
    raw = bp1_side.predict_raw("LightGBM (monotone)", m, x, FEATS)
    cal = bp1.fit_calibration(raw, y, raw, 0.02, 0.0005)
    champ = {
        "model_id": "TEST",
        "champion": "LightGBM (monotone)",
        "members": ["LightGBM (monotone)"],
        "member_files": {"LightGBM (monotone)": "final_lightgbm.joblib"},
        "features": FEATS,
        "calibration": cal,
        "calibration_regulatory": dict(cal, intercept=cal["intercept"] + 0.2),
        "policy_sha256": "0" * 64,
        "data_version": "dv_test",
        "pd_sha256": "1" * 64,
    }
    (md / "champion.json").write_text(json.dumps(champ))
    import os

    os.environ["CCR_ROOT"] = str(root)
    spec_ = importlib.util.spec_from_file_location(
        "bp1_scoring_app_test", REPO / "services" / "bp1_scoring" / "app.py"
    )
    mod = importlib.util.module_from_spec(spec_)
    sys.modules["bp1_scoring_app_test"] = mod
    spec_.loader.exec_module(mod)
    return TestClient(mod.app), m, champ


def test_health(client):
    c, _, _ = client
    h = c.get("/health").json()
    assert h["status"] == "ok" and h["features"] == 3 and h["champion"] == "LightGBM (monotone)"


def test_score_matches_library_and_regulatory_above(client):
    c, m, champ = client
    r = c.post(
        "/score", json={"obligor_id": "X1", "features": {"a": 1.5, "b": -0.2, "debt_to_ebitda_pos": None}}
    ).json()
    x = np.array([[1.5, -0.2, np.nan]], dtype=np.float32)
    expected = bp1.apply_calibration(
        bp1_side.predict_raw("LightGBM (monotone)", m, x, FEATS), champ["calibration"]
    )[0]
    assert r["pd_best_estimate"] == pytest.approx(expected, abs=1e-12)
    assert r["pd_regulatory"] > r["pd_best_estimate"] and len(r["reason_codes"]) <= 4


def test_engineered_feature_derived_and_missing_rejected(client):
    c, _, _ = client
    a = c.post(
        "/score",
        json={"obligor_id": "X2", "features": {"a": 0.1, "b": 0.0, "debt_to_ebitda": 3.0, "ebitda": 5.0}},
    )
    b = c.post(
        "/score", json={"obligor_id": "X2", "features": {"a": 0.1, "b": 0.0, "debt_to_ebitda_pos": 3.0}}
    )
    assert a.status_code == 200 and a.json()["pd_best_estimate"] == pytest.approx(
        b.json()["pd_best_estimate"]
    )
    bad = c.post("/score", json={"obligor_id": "X3", "features": {"a": 0.1}})
    assert bad.status_code == 422 and "missing_features" in bad.json()["detail"]


def test_batch(client):
    c, _, _ = client
    obs = [
        {"obligor_id": f"B{i}", "features": {"a": float(i) / 10, "b": 0.0, "debt_to_ebitda_pos": 1.0}}
        for i in range(50)
    ]
    r = c.post("/score/batch", json={"obligors": obs}).json()
    assert r["count"] == 50 and len(r["results"]) == 50
    pds = [x["pd_best_estimate"] for x in r["results"]]
    assert all(np.diff(pds) >= -1e-12)  # monotone in feature a (constraint +1)
