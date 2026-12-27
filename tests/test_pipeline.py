"""Unit tests on a synthetic fixture (no real data). Run:  pytest -q tests"""

import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import ccr_data.pipeline as pl  # noqa: E402  (path set just above)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    fx = tmp_path_factory.mktemp("fx")
    subprocess.run([sys.executable, str(ROOT / "tests" / "make_fixture.py"), str(fx)], check=True)
    cfg, contract, rules, source = pl.load_configs(ROOT / "config", "lombardo2022_us_bankruptcy.json")
    raw = pd.read_csv(
        fx / "raw_datasets" / "american_bankruptcy_dataset.csv", dtype=str, keep_default_na=False
    )
    panel, amb = pl.ingest(raw, source, cfg)
    panel, dup = pl.drop_duplicate_columns(panel, source, cfg)
    silver, reg = pl.repair(panel, amb, rules, cfg)
    ev = pl.build_events(raw, silver, source, cfg)
    gold = pl.build_targets(silver, ev, cfg)
    gold, feats = pl.build_features(gold)
    return dict(
        cfg=cfg,
        rules=rules,
        source=source,
        raw=raw,
        panel=panel,
        amb=amb,
        silver=silver,
        reg=reg,
        ev=ev,
        gold=gold,
        feats=feats,
        dup=dup,
        fx=fx,
    )


def test_units_whole_numbers_divided(built):
    r = built["raw"]
    p = built["panel"]
    row = p.iloc[0]
    src = r.loc[row.src_row, "X2"]
    expect = float(src) / 1000 if float(src) % 1 == 0 else float(src)
    assert np.isclose(row.total_assets, expect)


def test_duplicate_column_dropped(built):
    assert "total_revenue" not in built["panel"].columns and built["dup"]["total_revenue"] > 0.999


def test_repairs_only_move_ambiguous_cells_by_1000(built):
    reg = built["reg"]
    assert len(reg) > 0
    assert np.allclose(reg.value_after_musd / reg.value_before_musd, 1000.0)


def test_critical_rules_after_repair(built):
    res, *_ = pl.run_rules(built["silver"], built["rules"], built["cfg"])
    assert res.loc[res.severity == "critical", "pass_rate"].min() >= 0.995


def test_one_event_per_defaulted_obligor_and_nested_targets(built):
    g = built["gold"]
    assert g.target_1y.sum() == built["ev"].counts_as_default.sum()
    assert ((g.target_1y <= g.target_2y) & (g.target_2y <= g.target_3y)).all()
    assert (g.loc[g.target_1y == 1, "fiscal_year"] == g.loc[g.target_1y == 1, "last_fiscal_year"]).all()


def test_point_in_time(built):
    assert pl.point_in_time_proof(built["gold"])
    assert (built["gold"].statement_available_date > built["gold"].fiscal_year_end).all()


def test_intake_replay_matches_build(built):
    g = built["gold"]
    last = g.fiscal_year.max()
    new_raw = built["raw"].loc[g.loc[g.fiscal_year == last, "src_row"]].reset_index(drop=True)
    new, _, _, _ = pl.transform_new(
        new_raw, g[g.fiscal_year < last], built["source"], built["cfg"], built["rules"]
    )
    a = new.set_index("obligor_id").sort_index()[built["feats"]].astype(float)
    b = g[g.fiscal_year == last].set_index("obligor_id").sort_index()[built["feats"]].astype(float)
    assert (((a - b).abs() <= 1e-9) | (a.isna() & b.isna())).all().all()


def test_psi_zero_on_identical_distribution(built):
    base = pl.drift_baseline(built["gold"], ["roa"], built["cfg"])["roa"]
    x = built["gold"].loc[built["gold"].split == "train", "roa"]
    assert pl.psi(base, x) < 1e-3
