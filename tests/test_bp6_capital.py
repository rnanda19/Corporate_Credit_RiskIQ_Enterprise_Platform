"""Unit tests for the BP6 capital and stress library (src/ccr_model/bp6.py)."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ccr_model import bp6  # noqa: E402


def test_irb_reproduces_bcbs_reference_risk_weights():
    t = bp6.reference_check()
    assert t["pass"].all(), t[~t["pass"]]


def test_irb_monotone_and_defaulted_zero():
    pds = np.array([0.001, 0.005, 0.01, 0.05, 0.1])
    rw = bp6.risk_weight(pds, 0.45)
    assert np.all(np.diff(rw) > 0)
    assert bp6.risk_weight(0.01, 0.6) > bp6.risk_weight(0.01, 0.45)  # more LGD, more capital
    assert bp6.risk_weight(0.01, 0.45, m=5) > bp6.risk_weight(
        0.01, 0.45, m=1
    )  # longer maturity, more capital
    assert bp6.irb_k(1.0, 0.45) == 0.0
    assert bp6.risk_weight(0.0001, 0.45) == pytest.approx(bp6.risk_weight(0.0005, 0.45))  # PD floor


def test_conditional_pd_direction_and_ratio_solver():
    assert bp6.conditional_pd(0.01, -2, 0.2) > 0.01 > bp6.conditional_pd(0.01, 2, 0.2)
    p = np.array([0.002, 0.01, 0.05])
    z = bp6.z_for_pd_ratio(p, 0.2, 2.0)
    assert bp6.conditional_pd(p, z, 0.2).mean() / p.mean() == pytest.approx(2.0, rel=1e-6)


def test_mc_infinite_granularity_matches_closed_form():
    n, p = np.array([4000, 3000, 2000]), np.array([0.002, 0.01, 0.04])
    loss = bp6.mc_losses(n, p, 0.45, 1.0, 400_000, seed=1, bernoulli=False)
    el = float((n * p * 0.45).sum())
    ul = np.quantile(loss, 0.999) - el
    assert ul == pytest.approx(
        bp6.closed_form_unexpected(n, p, 0.45, 1.0), rel=0.05
    )  # tail noise with 400 draws beyond 99.9%
    lb = bp6.mc_losses(n, p, 0.45, 1.0, 100_000, seed=2, bernoulli=True)
    assert np.mean(lb) == pytest.approx(el, rel=0.02)


def test_reverse_stress_and_cet1():
    book = pd.DataFrame(
        {"pd_ttc": [0.005, 0.01, 0.03] * 100, "pd_reg": [0.006, 0.012, 0.035] * 100, "ead": 1.0}
    )
    base = bp6.scenario_metrics(book, 0.0, 0.2, 0.5, 0.6)
    cet1 = 0.12 * base["rwa"]
    r = bp6.reverse_stress(book, 0.2, 0.5, 0.6, cet1, base["expected_loss"], 0.07)
    s = bp6.scenario_metrics(book, r["z"], 0.2, 0.5, 0.6)
    assert bp6.cet1_ratio(cet1, s["expected_loss"], base["expected_loss"], s["rwa"]) == pytest.approx(
        0.07, abs=1e-6
    )
    assert 0 < r["probability"] < 0.5


def test_sba_rates():
    d = pd.DataFrame(
        {
            "approval_date": pd.to_datetime(["2000-01-01", "2001-06-01", "2001-06-01"]),
            "disbursed": 1,
            "loan_status": ["CHGOFF", "PIF", "EXEMPT"],
            "charge_off_date": pd.to_datetime(["2003-05-01", None, None]),
            "paid_in_full_date": pd.to_datetime([None, "2004-01-01", None]),
        }
    )
    t = bp6.sba_annual_rates(d, [2003]).iloc[0]
    assert t.active_loans == 3 and t.charged_off == 1


def _mini_model():
    return {
        "parameters": {
            "lgd_downturn": 0.6,
            "lgd_long_run": 0.55,
            "lgd_firb": 0.40,
            "maturity_years": 2.5,
            "rho": 0.2,
            "adverse_scenarios": ["severe"],
        },
        "grades": [{"grade_label": "G5", "pd_ttc": 0.017, "pd_reg": 0.019}],
        "scenarios": [{"scenario": "baseline", "z": -0.5}, {"scenario": "severe", "z": -1.0}],
    }


def test_obligor_capital_matches_formula():
    m = _mini_model()
    r = bp6.obligor_capital(
        m,
        [
            {"obligor_id": "a", "grade": "G5", "ead": 1e6},
            {"obligor_id": "b", "pd_reg": 0.019, "pd_ttc": 0.017, "ead": 1e6, "approach": "firb"},
        ],
    )
    assert r[0]["risk_weight"] == pytest.approx(float(bp6.risk_weight(0.019, 0.6, 2.5)), abs=1e-12)
    assert r[1]["risk_weight"] == pytest.approx(float(bp6.risk_weight(0.019, 0.40, 2.5)), abs=1e-12)
    assert r[0]["expected_loss_usd"] == pytest.approx(0.017 * 0.55 * 1e6)
    sev = r[0]["scenarios"]["severe"]
    assert sev["pd_point_in_time"] == pytest.approx(float(bp6.conditional_pd(0.017, -1.0, 0.2)))
    assert sev["expected_loss_usd"] == pytest.approx(sev["pd_point_in_time"] * 0.6 * 1e6)
    assert r[0]["scenarios"]["baseline"]["expected_loss_usd"] == pytest.approx(
        r[0]["scenarios"]["baseline"]["pd_point_in_time"] * 0.55 * 1e6
    )


def test_build_model_is_deterministic():
    pol = {
        "model_id": "T",
        "criteria_sha256": "x",
        "ead_each_usd": 1e6,
        "inputs_lock": {"bp3_rho": 0.2, "lgd_long_run": 0.55, "lgd_downturn": 0.6},
        "criteria": {
            "monte_carlo": {"scenarios": 20_000, "seed": 1},
            "definitions": {
                "lgd_firb": 0.4,
                "maturity_years": 2.5,
                "output_floor": 0.725,
                "sa_risk_weight": 1.0,
                "cet1_start": 0.12,
                "cet1_trigger": 0.07,
            },
        },
        "scenarios": [
            {"scenario": s, "source": "", "z": z}
            for s, z in (
                ("upside", -0.2),
                ("baseline", -0.5),
                ("downside", -0.7),
                ("severe", -0.9),
                ("sba_replay", -1.9),
                ("basel_99_9", -3.09),
            )
        ],
    }
    perf = pd.DataFrame(
        {
            "fiscal_year": [2015] * 300 + [2016] * 300,
            "grade": [3, 5, 7] * 200,
            "grade_label": ["G3", "G5", "G7"] * 200,
            "pd_ttc": [0.002, 0.017, 0.05] * 200,
            "pd_reg": [0.0025, 0.019, 0.06] * 200,
        }
    ).assign(ead=1e6)
    cyc = pd.DataFrame({"z": [-0.2, -0.5, -0.9, -0.4]})
    a, ta = bp6.build_model(perf, pol, cyc)
    b, _ = bp6.build_model(perf, pol, cyc)
    assert bp6.content_fingerprint(a) == bp6.content_fingerprint(b)
    sta = ta["stress_average"].set_index("scenario")
    assert (
        sta.loc["severe", "expected_loss_usd"]
        > sta.loc["downside", "expected_loss_usd"]
        > sta.loc["baseline", "expected_loss_usd"]
    )
    assert np.isfinite(a["reverse_stress"]["z_star"])


def test_grade_pds_full_precision(tmp_path):
    d = tmp_path / bp6.SCALE_REL.parent
    d.mkdir(parents=True)
    pd.DataFrame(
        {"label": ["G5"], "pd_best_estimate": [0.01700000000004], "pd_regulatory": [0.01900000000004]}
    ).to_csv(tmp_path / bp6.SCALE_REL, index=False)
    m = _mini_model()
    g = bp6.load_grade_pds(tmp_path, m)
    r = bp6.obligor_capital(m, [{"obligor_id": "a", "grade": "G5", "ead": 1.0}], g)[0]
    assert r["risk_weight"] == float(bp6.risk_weight(0.01900000000004, 0.6, 2.5))
    m["grades"][0]["pd_reg"] = 0.0191
    with pytest.raises(RuntimeError):
        bp6.load_grade_pds(tmp_path, m)
