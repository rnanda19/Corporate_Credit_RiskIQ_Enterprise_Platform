"""Unit tests for the BP4 early-warning library (src/ccr_model/bp4.py)."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ccr_model import bp4  # noqa: E402


def test_add_prior_year_only_exact_previous_year():
    f = pd.DataFrame(
        {
            "obligor_id": ["a", "a", "a", "b"],
            "fiscal_year": [2010, 2011, 2013, 2011],
            "pd": [0.01, 0.02, 0.03, 0.05],
        }
    )
    out = bp4.add_prior_year(f, ["pd"])
    assert np.isnan(out.loc[0, "pd_prev"])
    assert out.loc[1, "pd_prev"] == 0.01
    assert np.isnan(out.loc[2, "pd_prev"])  # 2012 missing: no carry-forward
    assert np.isnan(out.loc[3, "pd_prev"])


def test_build_signals_directions_and_names():
    n = 4
    f = pd.DataFrame(
        {
            "pd": [0.01, 0.02, 0.04, 0.08],
            "pd_prev": [0.01, 0.01, np.nan, 0.02],
            "grade": [3, 4, 5, 8],
            "grade_prev": [3, 3, np.nan, 5],
        }
    )
    for expr, _ in bp4.RATIO_DELTAS.values():
        for c in expr.split(" - "):
            f[c] = np.arange(n, dtype=float)
    for now, lags, _ in bp4.OWN_DRIFT.values():
        for c in (now, *lags):
            f[c] = 1.0
    for c in bp4.STATE_FLAGS:
        f[c] = 0
    s = bp4.build_signals(f)
    assert list(s.columns) == bp4.feature_names()
    assert s.loc[3, "notches_down"] == 3
    assert np.isclose(s.loc[1, "pd_log_ratio"], np.log(2))
    assert np.isnan(s.loc[2, "pd_log_ratio"])
    assert (
        bp4.bad_direction("d_roa") == -1
        and bp4.bad_direction("d_tl_to_ta") == 1
        and bp4.bad_direction("pd_level") == 1
    )


def test_capture_and_lift():
    a = np.array([1, 1, 0, 0, 0, 0], bool)
    y = np.array([1, 0, 1, 0, 0, 0])
    assert bp4.capture(a, y) == 0.5
    assert np.isclose(bp4.lift(a, y), 0.5 / 0.25)


def test_lift_ci_brackets_point_and_detects_signal():
    rng = np.random.default_rng(0)
    n = 6000
    cluster = np.repeat(np.arange(n // 3), 3)
    a = rng.random(n) < 0.1
    y = (rng.random(n) < np.where(a, 0.08, 0.01)).astype(int)
    r = bp4.lift_ci(a, y, cluster, n_boot=500, seed=1)
    assert r["lo"] <= r["lift"] <= r["hi"] and r["lo"] > 1
    assert r["clusters"] == n // 3


def test_tiers_shares_and_order():
    s = np.linspace(0, 1, 10001)
    cut = bp4.tier_cutoffs(s, {"Red": 0.02, "Amber": 0.03, "Watch": 0.05})
    t = bp4.assign_tier(s, cut)
    assert abs((t == "Red").mean() - 0.02) < 0.002 and abs((t != "None").mean() - 0.10) < 0.002
    assert cut["Red"] > cut["Amber"] > cut["Watch"]
    assert t[-1] == "Red" and t[0] == "None"


def test_lift_ci_empty_segment_is_nan():
    r = bp4.lift_ci(np.array([], bool), np.array([]), np.array([]), n_boot=10)
    assert np.isnan(r["lift"]) and r["clusters"] == 0


def test_raw_columns_cover_every_signal_input():
    cols = set(bp4.raw_columns())
    for expr, _ in bp4.RATIO_DELTAS.values():
        assert set(expr.split(" - ")) <= cols
    for now, lags, _ in bp4.OWN_DRIFT.values():
        assert {now, *lags} <= cols
    assert set(bp4.STATE_FLAGS) <= cols


def test_content_fingerprint_ignores_build_metadata_and_threads():
    rng = np.random.default_rng(0)
    X = pd.DataFrame(rng.normal(size=(3000, len(bp4.feature_names()))), columns=bp4.feature_names())
    y = (rng.random(3000) < 0.03).astype(int)
    m1 = bp4.fit_candidate("lightgbm", X, y, seed=1, threads=1)
    m2 = bp4.fit_candidate("lightgbm", X, y, seed=1, threads=2)
    assert m1["booster"] != m2["booster"]  # thread count is written into the booster text
    a = {**m1, "created_utc": "2026-01-01T00:00:00+00:00"}
    b = {**m2, "created_utc": "2026-06-01T00:00:00+00:00"}
    assert bp4.content_fingerprint(a) == bp4.content_fingerprint(b)
    assert np.array_equal(bp4.score_candidate(m1, X), bp4.score_candidate(m2, X))
    m3 = bp4.fit_candidate("lightgbm", X, y, seed=2, threads=1)
    assert bp4.content_fingerprint(m3) != bp4.content_fingerprint(m1)
