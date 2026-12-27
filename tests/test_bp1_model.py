"""Tests for the shared BP1 library (src/ccr_model/bp1.py)."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import roc_auc_score

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ccr_model import bp1  # noqa: E402

RNG = np.random.default_rng(42)


def _data(n=20000, rate=0.01):
    z = RNG.normal(size=n)
    y = (RNG.random(n) < 1 / (1 + np.exp(-(np.log(rate / (1 - rate)) + 1.2 * z)))).astype(int)
    return y, z + RNG.normal(scale=0.8, size=n)


def test_auc_matches_sklearn_with_ties():
    y, s = _data()
    s_t = np.round(s, 1)  # many ties
    assert bp1.auc(y, s) == pytest.approx(roc_auc_score(y, s), abs=1e-12)
    assert bp1.auc(y, s_t) == pytest.approx(roc_auc_score(y, s_t), abs=1e-12)


def test_boot_ci_brackets_point_and_matches_index_bootstrap():
    y, s = _data()
    lo, hi = bp1.boot_auc_ci(y, s, reps=400)
    a = bp1.auc(y, s)
    assert lo < a < hi
    idx = [roc_auc_score(y[i], s[i]) for i in (RNG.integers(0, len(y), len(y)) for _ in range(300))]
    lo2, hi2 = np.percentile(idx, [2.5, 97.5])
    assert abs(lo - lo2) < 0.015 and abs(hi - hi2) < 0.015


def test_boot_ci_deterministic():
    y, s = _data(5000)
    assert bp1.boot_auc_ci(y, s, reps=200) == bp1.boot_auc_ci(y, s, reps=200)


def test_calibration_hits_central_tendency_and_floor():
    y, s = _data()
    raw = 1 / (1 + np.exp(-s))
    cal = bp1.fit_calibration(raw, y, raw, target_mean=0.00778, floor=0.0005)
    p = bp1.apply_calibration(raw, cal)
    assert p.mean() == pytest.approx(0.00778, rel=1e-6)
    assert p.min() >= 0.0005
    assert bp1.auc(y, p) == pytest.approx(bp1.auc(y, raw), abs=2e-3)  # floor ties only


def test_engineered_feature():
    df = pd.DataFrame({"debt_to_ebitda": [2.0, -3.0, 5.0], "ebitda": [10.0, -1.0, 0.0]})
    out = bp1.add_engineered(df)
    assert out.debt_to_ebitda_pos.iloc[0] == 2.0 and out.debt_to_ebitda_pos.iloc[1:].isna().all()


def test_population_filters():
    g = pd.DataFrame(
        {
            "post_default_row": [0, 1, 0, 0, 0],
            "target_1y_observable": [1, 1, 0, 1, 1],
            "fiscal_year": [2010, 2010, 2010, 2018, 2017],
            "dq_critical_fail": [0, 0, 0, 0, 1],
            "target_1y": [0, 1, 0, 1, 0],
        }
    )
    assert len(bp1.apply_population(g, data_end_year=2018)) == 1


def test_select_features_keeps_constraints_and_drops_duplicates():
    n = 5000
    y, s = _data(n)
    df = pd.DataFrame(
        {
            "a": s,
            "a_copy": s * 2 + 1e-9,
            "b": RNG.normal(size=n),
            "c": -s + RNG.normal(size=n),
            "target_1y": y,
        }
    )
    r = bp1.select_features(df, ["a", "a_copy", "b", "c"], "target_1y", must_keep=["b"], max_features=3)
    sel = set(r.loc[r.selected, "feature"])
    assert "b" in sel and not {"a", "a_copy"} <= sel and len(sel) == 3


def test_psi_zero_for_same_distribution_and_hash_stable():
    x = RNG.normal(size=10000)
    assert bp1.psi(x, x) < 1e-9
    assert bp1.array_sha256(x) == bp1.array_sha256(x.copy())


def test_policy_tamper_detected(tmp_path):
    crit = {"version": "1.1.0", "x": 1}
    pol = {"criteria": crit, "criteria_sha256": bp1.criteria_hash(crit)}
    p = tmp_path / bp1.POLICY_REL
    p.parent.mkdir(parents=True)
    p.write_text(__import__("json").dumps(pol))
    assert bp1.load_policy(tmp_path)["criteria"]["x"] == 1
    pol["criteria"]["x"] = 2
    p.write_text(__import__("json").dumps(pol))
    with pytest.raises(RuntimeError):
        bp1.load_policy(tmp_path)


def test_information_value_matches_pandas_qcut():
    def iv_pandas(x, y, bins=10):
        df = pd.DataFrame({"x": x, "y": y})
        if df.x.nunique() > bins:
            df["b"] = pd.qcut(df.x, bins, duplicates="drop").astype(str)
        else:
            df["b"] = df.x.astype(str)
        df.loc[df.x.isna(), "b"] = "MISSING"
        g = df.groupby("b", observed=True).y.agg(["sum", "count"])
        bad, good = g["sum"] + 0.5, (g["count"] - g["sum"]) + 0.5
        pb, pg = bad / bad.sum(), good / good.sum()
        return float(((pb - pg) * np.log(pb / pg)).sum())

    y, s = _data(8000)
    s[::17] = np.nan
    flag = (s > 1).astype(float)
    lumpy = np.round(s, 0)
    for x in (s, flag, lumpy):
        assert bp1.information_value(x, y) == pytest.approx(iv_pandas(x, y), abs=1e-12)


def test_combine_logits():
    a, b = np.array([0.1, 0.5, 0.9]), np.array([0.1, 0.5, 0.9])
    assert np.allclose(bp1.combine_logits([a, b]), a)
    c = bp1.combine_logits([np.array([0.2]), np.array([0.8])])
    assert c[0] == pytest.approx(0.5)


@pytest.mark.parametrize(
    "name,spec",
    [
        (
            "LightGBM (monotone)",
            {"params": {"objective": "binary", "verbosity": -1, "learning_rate": 0.1}, "rounds": 20},
        ),
        ("XGBoost (monotone)", {"rounds": 20}),
        ("CatBoost (monotone)", {"rounds": 20}),
        ("EBM (monotone)", {}),
        ("Logistic regression", {"C": 0.1}),
    ],
)
def test_cv_fold_job_every_model(name, spec):
    from ccr_model import bp1_side

    n = 3000
    x = RNG.normal(size=(n, 3)).astype(np.float32)
    y = (RNG.random(n) < 1 / (1 + np.exp(-(-3 + 1.5 * x[:, 0])))).astype(int)
    raw, secs = bp1_side.cv_fold_job(name, spec, x[:2000], y[:2000], x[2000:], ["a", "b", "c"], [1, 0, 0], 1)
    assert raw.shape == (1000,) and np.all((raw > 0) & (raw < 1)) and secs >= 0
    assert bp1.auc(y[2000:], raw) > 0.6
    model = bp1_side.refit_job(name, spec, x, y, ["a", "b", "c"], [1, 0, 0], 1)
    assert np.allclose(bp1_side.predict_raw(name, model, x[:5], ["a", "b", "c"]).shape, (5,))


def test_fixed_effects_slope_recovers_true_slope_when_levels_differ():
    n = 60000
    g = np.repeat(np.arange(4), n // 4)
    z = RNG.normal(size=n)
    shift = np.array([-0.8, 0.6, -0.5, 0.3])[g]  # fold models differ in base level only
    true_logit = -4.8 + 1.6 * z
    y = (RNG.random(n) < 1 / (1 + np.exp(-true_logit))).astype(int)
    raw = 1 / (1 + np.exp(-(z + shift)))  # raw score = rank signal + fold-level shift
    pooled = bp1.fit_calibration(raw, y, raw, 0.01, 0.0005)
    fe = bp1.fit_calibration(raw, y, raw, 0.01, 0.0005, groups=g)
    assert abs(fe["slope"] - 1.6) < 0.12
    assert abs(fe["slope"] - 1.6) < abs(pooled["slope"] - 1.6)
    assert bp1.apply_calibration(raw, fe).mean() == pytest.approx(0.01, rel=1e-6)


def test_long_run_average_and_moc():
    yrs = np.arange(1999, 2015)
    rates = np.r_[[0.1, 0.1, 0.2], np.full(13, 1.0)]
    out = bp1.long_run_average(yrs, rates, (2002, 2014))
    assert out["lra"] == pytest.approx(1.0) and out["se"] == pytest.approx(0.0) and out["years"] == 13
    out2 = bp1.long_run_average(yrs, np.r_[np.zeros(3), np.tile([0.5, 1.5], 7)[:13]], (2002, 2014))
    assert out2["moc"] > 0 and out2["lra_with_moc"] > out2["lra"]


def test_weighted_auc_matrix_unit_weights_equals_auc():
    y, s = _data(4000)
    s = np.round(s, 1)
    w = np.ones((3, len(y)))
    assert np.allclose(bp1.weighted_auc_matrix(y, s, w), bp1.auc(y, s), atol=1e-12)


def test_paired_auc_difference():
    y, s = _data(8000)
    weak = s + RNG.normal(scale=2.0, size=len(s))
    out = bp1.boot_auc_diff_ci(y, s, weak, reps=300)
    assert out["diff"] > 0 and out["ci_low"] > 0 and out["ci_low"] < out["diff"] < out["ci_high"]
    same = bp1.boot_auc_diff_ci(y, s, s, reps=100)
    assert same["diff"] == 0 and same["ci_low"] == 0 and same["ci_high"] == 0


def test_decile_significance_flags_inversion():
    d = pd.DataFrame(
        {
            "decile": range(1, 4),
            "rows": [1000, 1000, 1000],
            "defaults": [9, 1, 30],
            "mean_pd": [0.002, 0.003, 0.03],
        }
    )
    out = bp1.decile_significance(d)
    assert np.isnan(out.inversion_p_value.iloc[0]) and out.inversion_p_value.iloc[1] < 0.05
    assert out.p_value_obs_vs_exp.iloc[0] < 0.05


def test_champion_roundtrip_and_reason_codes(tmp_path):
    import json

    import joblib

    from ccr_model import bp1_side

    n = 3000
    x = RNG.normal(size=(n, 3)).astype(np.float32)
    y = (RNG.random(n) < 1 / (1 + np.exp(-(-3 + 1.5 * x[:, 0])))).astype(int)
    feats = ["a", "b", "c"]
    spec = {"params": {"objective": "binary", "verbosity": -1}, "rounds": 20}
    m = bp1_side.refit_job("LightGBM (monotone)", spec, x, y, feats, [1, 0, 0], 1)
    joblib.dump(m, tmp_path / "final_lightgbm.joblib")
    cal = bp1.fit_calibration(
        bp1_side.predict_raw("LightGBM (monotone)", m, x, feats),
        y,
        bp1_side.predict_raw("LightGBM (monotone)", m, x, feats),
        0.05,
        0.0005,
    )
    champ = {
        "members": ["LightGBM (monotone)"],
        "member_files": {"LightGBM (monotone)": "final_lightgbm.joblib"},
        "features": feats,
        "calibration": cal,
        "calibration_regulatory": dict(cal, intercept=cal["intercept"] + 0.1),
    }
    (tmp_path / "champion.json").write_text(json.dumps(champ))
    c2, models = bp1_side.load_champion(tmp_path)
    pd_be = bp1_side.score_pd(c2, models, x)
    pd_reg = bp1_side.score_pd(c2, models, x, regulatory=True)
    assert pd_be.mean() == pytest.approx(0.05, rel=1e-6) and np.all(pd_reg >= pd_be)
    rc = bp1_side.reason_codes(bp1_side.contributions(c2, models, x[:50]), feats)
    assert len(rc) == 50 and all(len(r) <= 4 and set(r) <= set(feats) for r in rc)


def test_irb_corporate_risk_weight_reference_value():
    # Widely published reference: corporate, PD 1%, LGD 45%, M 2.5 -> risk weight about 92.3%
    assert bp1.irb_corporate_risk_weight(np.array([0.01]), lgd=0.45)[0] == pytest.approx(0.9232, abs=0.001)
    rw = bp1.irb_corporate_risk_weight(np.array([0.0005, 0.01, 0.05, 0.2]), lgd=0.40)
    assert np.all(np.diff(rw) > 0)
