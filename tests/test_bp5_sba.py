"""Unit tests for the BP5 SBA loss-calibration library (src/ccr_model/bp5.py); no data files needed."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ccr_model import bp5  # noqa: E402


def test_column_mapping_handles_spelling_and_case():
    old = [
        "AsOfDate",
        "GrossApproval",
        "SBAGuaranteedApproval",
        "ApprovalDate",
        "ApprovalFiscalYear",
        "TermInMonths",
        "LoanStatus",
        "ChargeOffDate",
        "GrossChargeoffAmount",
        "DeliveryMethod",
        "subpgmdesc",
        "SoldSecMrktInd",
        "BorrName",
        "BankName",
    ]
    m = bp5.map_columns(old)
    assert m["missing_required"] == []
    assert m["mapping"]["gross_charge_off"] == "GrossChargeoffAmount"
    assert m["mapping"]["processing_method"] == "DeliveryMethod"
    assert "BorrName" in m["identifier_columns_skipped"] and "BorrName" not in m["mapping"].values()
    low = bp5.map_columns([c.lower() for c in old])
    assert low["missing_required"] == []
    assert bp5.map_columns(["GrossApproval"])["missing_required"]


def test_scheduled_balance_level_payment():
    # zero rate: straight line; full term: zero; start: principal
    assert bp5.scheduled_balance([1200], [0], [12], [6])[0] == pytest.approx(600)
    assert bp5.scheduled_balance([1000], [6], [120], [0])[0] == pytest.approx(1000)
    assert bp5.scheduled_balance([1000], [6], [120], [120])[0] == pytest.approx(0, abs=1e-9)
    b = bp5.scheduled_balance([100_000] * 3, [6] * 3, [120] * 3, [12, 60, 108])
    assert b[0] > b[1] > b[2] > 0
    # level payment: balance after half the term exceeds half the principal at a positive rate
    assert b[1] > 50_000


def _loans(**kw):
    base = dict(
        gross_approval=[100_000.0],
        sba_guaranteed=[75_000.0],
        gross_charge_off=[40_000.0],
        term_months=[120.0],
        interest_rate=[6.0],
        revolver=[0],
        default=[1],
        guaranteed_share=[0.75],
        approval_date=[pd.Timestamp("2005-01-01")],
        first_disbursement_date=[pd.Timestamp("2005-02-01")],
        charge_off_date=[pd.Timestamp("2009-02-01")],
    )
    base.update(kw)
    return pd.DataFrame(base)


def test_measure_losses_primary_on_approved_amount_and_upper_bound():
    L = bp5.measure_losses(_loans(), 12)
    assert L.ead_est[0] == 100_000 and L.lgd_est[0] == pytest.approx(0.4)  # loss / approved amount
    assert L.ead_est[0] * L.lgd_est[0] == pytest.approx(40_000)  # EAD x LGD = actual loss
    assert L.lender_loss[0] == pytest.approx(10_000)
    assert L.lgd_amortised[0] >= L.lgd_est[0]  # balance <= approval -> upper bound
    # charged off after the scheduled maturity: amortised balance 0 -> floor binds (LGD 100%); primary
    # unchanged
    late = bp5.measure_losses(_loans(charge_off_date=[pd.Timestamp("2020-01-01")]), 12)
    assert (
        late.charged_off_after_maturity[0] == 1
        and late.amortised_floor_binds[0] == 1
        and late.lgd_amortised[0] == 1.0
    )
    assert late.lgd_est[0] == pytest.approx(0.4)
    over = bp5.measure_losses(_loans(gross_charge_off=[103_000.0]), 12)
    assert over.lgd_est[0] == 1.0 and over.lgd_capped[0] == 1
    # a longer workout lag means an earlier default date, a higher balance and a lower upper bound
    assert (
        bp5.measure_losses(_loans(), 24).lgd_amortised[0] < bp5.measure_losses(_loans(), 0).lgd_amortised[0]
    )


def test_clean_and_dq_rules():
    raw = pd.DataFrame(
        {
            "gross_approval": ["$100,000.00", "0", "50000", "80000"],
            "sba_guaranteed": ["75000", "0", "25000", "60000"],
            "approval_date": ["01/15/2005", "01/15/2005", "2006-03-01", "2007-05-05"],
            "approval_fy": ["2005", "2005", "2006", "2007"],
            "term_months": ["120", "84", "84", "60"],
            "loan_status": ["CHGOFF", "P I F", "PIF", "chgoff"],
            "charge_off_date": ["03/01/2009", "", "", ""],
            "gross_charge_off": ["40000", "0", "500", "1000"],
        }
    )
    d = bp5.clean(raw, pd.Timestamp("2026-06-30"))
    assert d.gross_approval[0] == 100_000 and d.approval_date[2] == pd.Timestamp("2006-03-01")
    assert list(d.loan_status) == ["CHGOFF", "PIF", "PIF", "CHGOFF"]  # SBA's "P I F" normalised
    f = bp5.dq_flags(d, pd.Timestamp("2026-06-30"))
    assert not f.iloc[0].any()  # clean charged-off loan
    assert f.R1_approval_positive[1]
    assert f.R7_pif_no_loss[2]  # paid in full with a loss
    assert f.R4_chargeoff_complete[3]  # charged off without a date
    f2 = bp5.dq_flags(d, pd.Series(pd.Timestamp("2026-06-30"), index=d.index))
    assert f.equals(f2)


def test_fingerprint_is_content_only_and_psi():
    a = pd.DataFrame({"x": [1, 2, 3], "y": ["a", "b", "c"]})
    assert bp5.frame_fingerprint(a) == bp5.frame_fingerprint(a.copy())
    assert bp5.frame_fingerprint(a) != bp5.frame_fingerprint(a.assign(x=[1, 2, 4]))
    assert bp5.psi(np.array([10, 20, 30]), np.array([10, 20, 30])) == pytest.approx(0)
    assert bp5.psi(np.array([10, 20, 30]), np.array([30, 20, 10])) > 0.1


def test_segments_and_cdr5():
    d = pd.DataFrame(
        {
            "default": [1, 1, 0, 1],
            "disbursed": [1, 1, 1, 1],
            "lgd_est": [0.5, 0.7, np.nan, 0.2],
            "gross_charge_off": [5, 7, 0, 2],
            "seg": ["A", "A", "A", "B"],
            "chargeoff_within_5y": [1, 0, 0, 1],
        }
    )
    t = bp5.segment_table(d, "seg")
    assert (
        t.set_index("seg").loc["A", "mean"] == pytest.approx(0.6)
        and t.set_index("seg").loc["A", "charge_offs"] == 2
    )
    c = bp5.cumulative_chargeoff_rate(d, "seg").set_index("seg")
    assert c.loc["A", "cdr5_pct"] == pytest.approx(100 / 3)


def _toy(n=1500, seed=0):
    rng = np.random.default_rng(seed)
    d = pd.DataFrame(
        {
            "gross_approval": rng.uniform(20_000, 2_000_000, n),
            "term_months": rng.choice([60, 84, 120, 300], n),
            "guaranteed_share": rng.choice([0.5, 0.75, 0.85], n),
            "interest_rate": rng.uniform(5, 10, n),
            "variable_rate": rng.integers(0, 2, n),
            "collateral_y": rng.integers(0, 2, n),
            "revolver": rng.integers(0, 2, n),
            "franchise": 0,
            "jobs": rng.integers(0, 30, n).astype(float),
            "business_type": rng.choice(["CORPORATION", "INDIVIDUAL"], n),
            "sector": rng.choice(["Retail trade", "Construction"], n),
            "business_age": "Unknown",
            "processing_method": "7A GENERAL",
            "region": rng.choice(["West", "South"], n),
        }
    )
    d["log_approval"] = np.log(d.gross_approval)
    d["collateral"] = np.where(d.collateral_y == 1, "Y", "N")
    d["size_band"] = pd.cut(d.gross_approval, bp5.SIZE_EDGES, labels=bp5.SIZE_LABELS).astype(str)
    d["term_band"] = pd.cut(d.term_months, bp5.TERM_EDGES, labels=bp5.TERM_LABELS).astype(str)
    y = np.clip(
        0.8 - 0.3 * d.collateral_y + 0.1 * d.revolver - 0.05 * (d.term_months > 180) + rng.normal(0, 0.1, n),
        0,
        1,
    )
    return d, y.to_numpy()


@pytest.mark.parametrize("name", bp5.CANDIDATE_NAMES)
def test_candidates_fit_predict_and_rebuild_identically(name):
    d, y = _toy()
    m1, m2 = bp5.fit_candidate(name, d, y, threads=2), bp5.fit_candidate(name, d, y, threads=2)
    assert bp5.content_fingerprint(m1) == bp5.content_fingerprint(m2)
    p = bp5.predict(m1, d)
    assert p.shape == (len(d),) and np.all((p >= 0) & (p <= 1))
    assert abs(p.mean() - y.mean()) < 0.03
    # collateral lowers LGD in the toy data: every candidate must rank it that way
    assert p[d.collateral_y.to_numpy() == 1].mean() < p[d.collateral_y.to_numpy() == 0].mean()


def test_downturn_addon_never_lowers_lgd():
    d, y = _toy()
    m = bp5.fit_candidate("segment_table", d, y)
    m["downturn_addon"] = {"portfolio": 0.05, "segments": {"<=$150K | <=7 years": 0.10}}
    lr = bp5.predict(m, d)
    assert np.all(bp5.downturn_lgd(m, d, lr) >= lr)


def test_service_frame_matches_notebook_scoring_and_reason_codes():
    d, y = _toy()
    m = bp5.fit_candidate("lightgbm", d, y, threads=2)
    m["downturn_addon"] = {"portfolio": 0.05, "segments": {}}
    recs = [
        {c: (r[c].item() if hasattr(r[c], "item") else r[c]) for c in bp5.REQUEST_FIELDS}
        for _, r in d.head(50).iterrows()
    ]
    f = bp5.loan_frame(recs)
    assert np.allclose(bp5.predict(m, f), bp5.predict(m, d.head(50)), atol=0, rtol=0)
    why = bp5.reason_codes(m, d.head(5))
    assert len(why) == 5 and all(len(w) <= 3 for w in why)


def test_prediction_identical_for_any_thread_count():
    d, y = _toy()
    m = bp5.fit_candidate("lightgbm", d, y, threads=2)
    assert np.array_equal(bp5.predict(m, d, threads=1), bp5.predict(m, d))
    assert bp5.reason_codes(m, d.head(20), threads=1) == bp5.reason_codes(m, d.head(20))
