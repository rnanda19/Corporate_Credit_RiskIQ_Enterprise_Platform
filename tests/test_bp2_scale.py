"""Tests for the BP2 master-scale library (src/ccr_model/bp2.py)."""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy.stats import beta, binom

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ccr_model import bp1, bp2  # noqa: E402

RNG = np.random.default_rng(7)
FLOOR = 0.0005


def _portfolio(n=40000, lra=0.01):
    pd_ = np.exp(RNG.normal(np.log(0.004), 1.1, n)).clip(FLOOR, 0.6)
    y = (RNG.random(n) < pd_).astype(int)
    return pd_, y


def test_geometric_edges_and_assignment_lower_bound_inclusive():
    e = bp2.geometric_edges(0.001, 2.0, 10)
    assert len(e) == 9 and e[0] == pytest.approx(0.001) and e[-1] == pytest.approx(0.256)
    g = bp2.assign_grade(np.array([0.0005, 0.000999, 0.001, 0.0019, 0.002, 0.9]), e)
    assert g.tolist() == [1, 1, 2, 2, 3, 10]


def test_band_labels_and_midpoints():
    e = bp2.geometric_edges(0.001, 2.0, 10)
    lab = bp2.band_labels(e, FLOOR)
    assert lab[0] == "< 0.10%" and lab[1] == "0.10%-0.20%" and lab[-1] == ">= 25.60%"
    m = bp2.midpoints(e, FLOOR)
    assert len(m) == 10 and np.all(np.diff(m) > 0)
    assert m[1] == pytest.approx(np.sqrt(0.001 * 0.002))


def test_grade_table_keeps_empty_grades():
    t = bp2.grade_table(np.array([1, 1, 3]), np.array([0, 1, 0]), np.array([0.01, 0.02, 0.03]), 4)
    assert t.rows.tolist() == [2, 0, 1, 0] and t.defaults.tolist() == [1, 0, 0, 0]
    assert np.isnan(t.observed_dr[1]) and t.share.sum() == pytest.approx(1.0)


def test_jeffreys_and_binomial_tests_match_scipy():
    d, n, p = np.array([3, 0, 12]), np.array([400, 900, 500]), np.array([0.005, 0.001, 0.01])
    assert np.allclose(bp2.jeffreys_test_p(d, n, p), beta.cdf(p, d + 0.5, n - d + 0.5))
    assert np.allclose(bp2.binomial_test_p(d, n, p), binom.sf(d - 1, n, p))
    assert np.allclose(bp2.binomial_over_p(d, n, p), binom.cdf(d, n, p))
    lo, hi = bp2.jeffreys_interval(d, n)
    assert lo[1] == 0.0 and np.all(lo <= d / n) and np.all(hi >= d / n)


def test_traffic_light():
    assert bp2.traffic_light([0.5, 0.03, 0.001, np.nan]).tolist() == ["green", "amber", "red", "n/a"]


def test_isotonic_pava_weighted():
    out = bp2.isotonic_increasing([0.01, 0.005, 0.02], [1, 3, 1])
    assert np.all(np.diff(out) >= 0)
    assert out[0] == pytest.approx(out[1]) == pytest.approx((0.01 + 3 * 0.005) / 4)


def test_estimators_monotone_floored_and_central_tendency():
    pd_, y = _portfolio()
    e = bp2.geometric_edges(0.001, 2.0, 10)
    g = bp2.assign_grade(pd_, e)
    t = bp2.grade_table(g, y, pd_, 10)
    for est in bp2.ESTIMATORS:
        gp = bp2.estimate_grade_pd(est, g, y, pd_, e, 0.012, FLOOR)
        assert len(gp) == 10 and np.all(np.diff(gp) >= -1e-15) and gp.min() >= FLOOR
    gp = bp2.estimate_grade_pd("empirical_jeffreys", g, y, pd_, e, 0.012, FLOOR)
    assert (t.share * gp).sum() == pytest.approx(0.012, rel=1e-6)


def test_empirical_estimator_handles_empty_grades():
    pd_ = np.r_[np.full(500, 0.003), np.full(500, 0.05)]
    y = np.r_[np.zeros(498), np.ones(2), np.zeros(475), np.ones(25)].astype(int)
    e = bp2.geometric_edges(0.001, 2.0, 10)
    gp = bp2.estimate_grade_pd("empirical_jeffreys", bp2.assign_grade(pd_, e), y, pd_, e, 0.027, FLOOR)
    assert np.all(np.isfinite(gp)) and np.all(np.diff(gp) >= -1e-15) and gp.max() < 1


def test_calibration_slope_recovers_truth():
    pd_, y = _portfolio(80000)
    s = bp2.calibration_slope(y, pd_)
    assert s["slope_ci95"][0] < 1 < s["slope_ci95"][1] and abs(s["intercept"]) < 0.3


def test_hhi_psi_and_hosmer_lemeshow():
    assert bp2.hhi([1, 1, 1, 1]) == pytest.approx(0.25)
    assert bp2.psi_counts([10, 20, 30], [10, 20, 30]) == pytest.approx(0.0, abs=1e-9)
    assert bp2.psi_counts([10, 20, 30], [30, 20, 10]) > 0.1
    hl = bp2.hosmer_lemeshow(
        np.array([5, 10, 20]), np.array([1000, 1000, 1000]), np.array([0.005, 0.01, 0.02])
    )
    assert hl["p_value"] > 0.5 and hl["dof"] == 1


def test_migration_matrix_counts_only_consecutive_years():
    f = pd.DataFrame(
        {
            "obligor_id": ["a", "a", "a", "b", "b"],
            "fiscal_year": [2010, 2011, 2013, 2010, 2011],
            "grade": [2, 3, 3, 1, 1],
        }
    )
    m, s = bp2.migration_matrix(f, 3)
    assert s["pairs"] == 2 and m.loc["G2", "G3"] == 1 and m.loc["G1", "G1"] == 1
    assert s["share_same"] == pytest.approx(0.5) and s["share_within_1"] == pytest.approx(1.0)


def test_scale_roundtrip_fingerprint_and_apply(tmp_path):
    e = bp2.geometric_edges(0.001, 2.0, 10)
    gp = bp2.midpoints(e, FLOOR)
    s = bp2.build_scale("test", e, gp, 1.13, FLOOR)
    assert s["grades"][-1]["label"] == "D" and s["grades"][-1]["pd_best_estimate"] == 1.0
    assert all(g["pd_regulatory"] >= g["pd_best_estimate"] for g in s["grades"])
    p = tmp_path / bp2.SCALE_REL
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps(s))
    assert bp2.load_scale(tmp_path)["scale_sha256"] == s["scale_sha256"]
    r = bp2.apply_scale(np.array([0.0006, 0.003, 0.5]), s)
    assert r["grade"].tolist() == [1, 3, 10] and r["grade_pd"][1] == pytest.approx(gp[2])
    s2 = json.loads(p.read_text())
    s2["grades"][0]["pd_best_estimate"] = 0.9
    p.write_text(json.dumps(s2))
    with pytest.raises(RuntimeError):
        bp2.load_scale(tmp_path)


def test_policy_tamper_detected(tmp_path):
    crit = {"version": "1.0.0", "calibration": {"slope_min": 0.8}}
    p = tmp_path / bp2.POLICY_REL
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps({"criteria": crit, "criteria_sha256": bp1.criteria_hash(crit)}))
    assert bp2.load_policy(tmp_path)["criteria"]["calibration"]["slope_min"] == 0.8
    crit["calibration"]["slope_min"] = 0.5
    p.write_text(json.dumps({"criteria": crit, "criteria_sha256": "x" * 64}))
    with pytest.raises(RuntimeError):
        bp2.load_policy(tmp_path)


# ------------------------------------------------ policy v1.2.0: recalibration layer and band coherence
def _sshape_sample(n=20000, seed=7):
    rng = np.random.default_rng(seed)
    pd_ = np.exp(rng.uniform(np.log(0.0005), np.log(0.4), n))
    z = np.log(pd_ / (1 - pd_))
    true = 1 / (1 + np.exp(-(-0.4 + 0.75 * z)))  # BP1 PD compressed against the truth
    y = (rng.uniform(size=n) < true).astype(int)
    return pd_, y


@pytest.mark.parametrize("method", ["none", "logit_linear", "isotonic_binned"])
def test_recalibration_is_monotone_and_hits_central_tendency(method):
    pd_, y = _sshape_sample()
    rec = bp2.fit_recalibration(pd_, y, method, target_mean=0.02, floor=0.0003)
    out = bp2.apply_recalibration(np.sort(pd_), rec)
    assert np.all(np.diff(out) >= 0)
    if method != "none":
        assert abs(bp2.apply_recalibration(pd_, rec).mean() / 0.02 - 1) < 0.02
    else:
        assert np.array_equal(out, np.sort(pd_))


def test_recalibrated_scale_round_trip_and_hash():
    pd_, y = _sshape_sample()
    rec = bp2.fit_recalibration(pd_, y, "isotonic_binned", 0.02, 0.0003, n_bins=20, min_slope=0.5)
    edges = bp2.geometric_edges(0.001, 2.0, 10)
    pr = bp2.apply_recalibration(pd_, rec)
    g = bp2.assign_grade(pr, edges)
    gpd = bp2.estimate_grade_pd("model_mean", g, y, pr, edges, 0.02, 0.0003)
    s = bp2.build_scale("t", edges, gpd, 1.1, 0.0003, recalibration=rec)
    assert "recalibration" in s and bp2.scale_sha256(s) == s["scale_sha256"]
    r = bp2.apply_scale(pd_, s)
    assert np.array_equal(r["grade"], g) and np.allclose(r["pd_recalibrated"], pr)
    s2 = dict(s, recalibration=dict(rec, shift=rec["shift"] + 0.1))
    assert bp2.scale_sha256(s2) != s["scale_sha256"]  # tampering with the layer breaks the fingerprint


def test_band_coherence():
    edges = [0.001, 0.002, 0.004]
    assert bp2.band_coherence([0.0005, 0.0015, 0.003, 0.01], edges, [50, 50, 50, 50]) == []
    assert bp2.band_coherence([0.0012, 0.0015, 0.005, 0.01], edges, [50, 50, 50, 50], 20) == [1, 3]
    assert bp2.band_coherence([0.0012, 0.0015, 0.005, 0.01], edges, [5, 50, 50, 50], 20) == [3]
