"""Unit tests for the BP3 expected-credit-loss library (src/ccr_model/bp3.py)."""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ccr_model import bp3  # noqa: E402

GPD = np.array([0.001, 0.0017, 0.008, 0.017, 0.032, 0.053, 0.092, 0.131, 0.156])


def _counts(n=9, seed=3):
    rng = np.random.default_rng(seed)
    c = rng.integers(0, 50, size=(n, n + 1)).astype(float)
    c[np.arange(n), np.arange(n)] += 500
    return c


def test_term_structures_monotone_and_anchored():
    coh = pd.DataFrame(
        [
            {"grade": g, "horizon": h, "rows": 1000, "defaults": int(1000 * min(0.9, GPD[g - 1] * h * 1.1))}
            for g in range(1, 10)
            for h in (1, 2, 3)
        ]
    )
    for m in bp3.TERM_STRUCTURES:
        cum = bp3.term_structure(m, GPD, 5, cohort=coh, counts=_counts())
        chk = bp3.structure_checks(cum)
        assert all(chk.values()), (m, chk)
        assert np.allclose(cum[:, 0], np.maximum.accumulate(GPD), atol=1e-12), m


def test_markov_year_one_equals_grade_pd():
    cum = bp3.markov_anchored(_counts(), GPD, 3)
    assert np.allclose(cum[:, 0], GPD)
    assert (cum[:, 2] > cum[:, 0]).all()


def test_transition_counts_rows():
    f = pd.DataFrame(
        {
            "obligor_id": [1, 1, 1, 2, 2],
            "fiscal_year": [2006, 2007, 2008, 2006, 2007],
            "grade": [2, 3, 3, 5, 5],
            "default_1y": [0, 0, 0, 0, 1],
        }
    )
    c = bp3.transition_counts(f, 9)
    assert c[1, 2] == 1 and c[2, 2] == 1 and c[4, 4] == 1 and c[4, 9] == 1 and c.sum() == 4


def test_scenarios_order_and_conditional_pd():
    z = np.array([-1.2, -0.5, 0.1, 0.4, 1.0, -0.2, 0.3])
    s = bp3.scenario_z(z, {"upside": "p80", "baseline": "p50", "downside": "p20", "severe": "min"})
    assert s["severe"] <= s["downside"] <= s["baseline"] <= s["upside"]
    assert bp3.conditional_pd(0.01, -1.0) > bp3.conditional_pd(0.01, 0.0) > bp3.conditional_pd(0.01, 1.0)
    p = bp3.z_path(-1.0, 0.0, 4, 2, 1)
    assert np.allclose(p, [-1.0, -1.0, -0.5, 0.0])
    dr = np.array([0.005, 0.02])
    zz = bp3.implied_z(dr, 0.01, 0.2)
    assert np.allclose(bp3.conditional_pd(0.01, zz, 0.2), dr)


def test_conditional_term_structure_ordering():
    cum = bp3.markov_anchored(_counts(), GPD, 3)
    bad = bp3.conditional_term_structure(cum, np.array([-1.0, -1.0, -0.5]))
    good = bp3.conditional_term_structure(cum, np.array([1.0, 1.0, 0.5]))
    assert (bad >= good).all() and all(bp3.structure_checks(bad).values())


def test_scenario_reversion_to_ttc():
    cum = bp3.markov_anchored(_counts(), GPD, 3)
    w = bp3.reversion_weights(4, 2, 1)
    assert np.allclose(w, [1, 1, 0.5, 0])
    sev = bp3.scenario_term_structure(cum, -1.0, 2, 1)
    up = bp3.scenario_term_structure(cum, 1.0, 2, 1)
    assert (sev >= up).all() and all(bp3.structure_checks(sev).values())
    hz, hs = bp3.hazards_from_cumulative(cum), bp3.hazards_from_cumulative(
        bp3.scenario_term_structure(cum, -1.0, 1, 0)
    )
    assert np.allclose(hs[:, 1:], hz[:, 1:], atol=1e-9)  # after the forecast period: back to the TTC hazard


def test_staging_rules():
    g = np.array([2, 4, 6, 3, 5])
    g0 = np.array([2, 2, 6, 1, 2])
    life = np.array([0.003, 0.03, 0.15, 0.006, 0.05])
    life0 = np.array([0.003, 0.003, 0.15, 0.002, 0.003])
    s = bp3.stage(g, g0, life, life0, {"type": "notches", "n": 2}, backstop_grade=6, lcr_max_grade=3)
    assert s.tolist() == [1, 2, 2, 1, 2]  # G3 from G1 is exempt (low credit risk)
    s = bp3.stage(g, g0, life, life0, {"type": "backstop_only"}, backstop_grade=6, lcr_max_grade=3)
    assert s.tolist() == [1, 1, 2, 1, 1]
    s = bp3.stage(g, g0, life, life0, {"type": "relative", "multiple": 2, "abs_pp": 0.5}, 6, 3)
    assert s.tolist() == [1, 2, 2, 1, 2]


def test_ecl_properties():
    cum = bp3.markov_anchored(_counts(), GPD, 3)
    rows = cum[[0, 4, 8]]
    out = bp3.ecl(rows, np.array([1, 2, 2]), lgd=0.4, ead=1e7, eir=0.06)
    assert (out["ecl_lifetime"] >= out["ecl_12m"]).all()
    assert out["ecl_ifrs9"][0] == out["ecl_12m"][0] and out["ecl_ifrs9"][1] == out["ecl_lifetime"][1]
    assert (out["cecl"] >= out["ecl_lifetime"] - 1e-9).all()  # undiscounted >= discounted
    hi = bp3.ecl(rows, np.array([2, 2, 2]), 0.4, 1e7, 0.12)["ecl_lifetime"]
    assert (hi <= out["ecl_lifetime"] + 1e-9).all()


def test_overdispersion_interval():
    assert bp3.overdispersion([10, 10, 10], [1000, 1000, 1000]) == 1.0
    phi = bp3.overdispersion(
        [51, 59, 58, 23, 35, 25, 26, 28, 32], [4116, 3998, 3843, 3727, 3610, 3486, 3458, 3464, 3483]
    )
    assert phi > 2
    mu, lo, hi = bp3.defaults_interval_od(np.full(1000, 0.01), phi)
    mu1, lo1, hi1 = bp3.defaults_interval_od(np.full(1000, 0.01), 1.0)
    assert lo < lo1 < mu == mu1 < hi1 < hi


def test_model_record_and_engine(tmp_path):
    cum = bp3.markov_anchored(_counts(), GPD, 3)
    scn = {
        s: {"z": z, "weight": w, "cum": bp3.scenario_term_structure(cum, z, 2, 1)}
        for s, z, w in (("upside", 0.5, 0.2), ("baseline", 0.0, 0.5), ("severe", -1.5, 0.3))
    }
    sicr = {"name": "notches_2", "rule": {"type": "notches", "n": 2}, "backstop_grade": 6, "lcr_max_grade": 3}
    params = {"lgd": 0.4, "ead": 1e7, "eir": 0.06, "horizon": 3, "rs_years": 2, "reversion_years": 1}
    m = bp3.build_model("markov_anchored", cum, scn, sicr, params)
    (tmp_path / bp3.MODEL_REL).parent.mkdir(parents=True)
    (tmp_path / bp3.MODEL_REL).write_text(json.dumps(m))
    m2 = bp3.load_model(tmp_path)
    g, g0 = np.array([1, 4, 7, 9]), np.array([1, 2, 7, 3])
    e = bp3.ecl_engine(m2, g, g0)
    assert e.stage.tolist() == [1, 2, 2, 2]
    w = sum(scn[s]["weight"] * e[f"ecl_ifrs9_{s}"] for s in scn)
    assert np.allclose(w, e.ecl_ifrs9_weighted)
    assert (e.ecl_ifrs9_severe >= e.ecl_ifrs9_baseline).all() and (
        e.ecl_ifrs9_baseline >= e.ecl_ifrs9_upside
    ).all()
    m2["params"]["lgd"] = 0.5
    (tmp_path / bp3.MODEL_REL).write_text(json.dumps(m2))
    try:
        bp3.load_model(tmp_path)
        raise AssertionError("tampering not detected")
    except RuntimeError:
        pass
