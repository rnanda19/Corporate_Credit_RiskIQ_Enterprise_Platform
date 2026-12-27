"""BP6 Capital and Stress Testing - shared library.

Basel IRB (internal ratings-based) corporate capital (Basel Framework CRE31), Vasicek single-factor stress of
PDs,
Monte Carlo loss distribution (closed-form cross-check), CET1 (Common Equity Tier 1) ratio under stress,
reverse
stress test and an SBA (U.S. Small Business Administration) real-loan downturn replay. Used by the BP6
notebooks,
the tests and the capital service so every number is computed the same way.

Sign convention (as BP3): systematic factor z > 0 = benign year, z < 0 = stressed year;
    PD(z) = Phi((Phi^-1(PD) - sqrt(rho) z) / sqrt(1 - rho)).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

from ccr_model import bp1

BP_FOLDER = "BP6_Capital_Stress_Testing"
POLICY_REL = Path(BP_FOLDER) / "config" / "bp6_policy.json"
MODEL_REL = Path(BP_FOLDER) / "models" / "capital_model.json"
CONFIDENCE = 0.999  # Basel IRB confidence level
PD_FLOOR = 0.0005  # Basel 3.1 corporate PD floor (0.05%)

# BCBS illustrative IRB risk weights, corporate exposures, LGD 45%, M 2.5 years (risk weight in %)
REFERENCE_RW = {
    0.0003: 14.44,
    0.0005: 19.65,
    0.001: 29.65,
    0.0025: 49.47,
    0.004: 62.72,
    0.005: 69.61,
    0.0075: 82.78,
    0.01: 92.32,
    0.013: 100.95,
    0.015: 105.59,
    0.02: 114.86,
    0.025: 122.16,
    0.03: 128.44,
    0.04: 139.58,
    0.05: 149.86,
    0.06: 159.61,
    0.1: 193.09,
    0.15: 221.54,
    0.2: 238.23,
}


def load_policy(project_root: Path, expected_sha256: str | None = None) -> dict:
    p = Path(project_root) / POLICY_REL
    policy = json.loads(p.read_text(encoding="utf-8"))
    actual = bp1.criteria_hash(policy["criteria"])
    if actual != policy["criteria_sha256"]:
        raise RuntimeError(
            "bp6_policy.json criteria do not match their stored SHA-256 - edited after freezing. Re-run "
            "BP6_01."
        )
    if expected_sha256 and not actual.startswith(expected_sha256):
        raise RuntimeError(f"BP6 policy SHA-256 {actual[:16]} is not the expected {expected_sha256[:16]}.")
    return policy


# ------------------------------------------------------------------ Basel IRB (CRE31)
def asset_correlation(pd_) -> np.ndarray:
    """Corporate asset correlation R (CRE31.5), no SME firm-size adjustment."""
    p = np.asarray(pd_, float)
    w = (1 - np.exp(-50 * p)) / (1 - np.exp(-50))
    return 0.12 * w + 0.24 * (1 - w)


def maturity_b(pd_) -> np.ndarray:
    return (0.11852 - 0.05478 * np.log(np.asarray(pd_, float))) ** 2


def irb_k(pd_, lgd, m=2.5, floor: float = PD_FLOOR) -> np.ndarray:
    """Capital requirement K per unit of EAD (unexpected loss at 99.9%, maturity-adjusted). PD = 1 -> 0
    (defaulted).
    """
    p = np.clip(np.asarray(pd_, float), floor, 1.0)
    lgd = np.asarray(lgd, float)
    r = asset_correlation(p)
    b = maturity_b(np.minimum(p, 0.999999))
    with np.errstate(divide="ignore", invalid="ignore"):
        cond = norm.cdf(
            (norm.ppf(np.minimum(p, 0.999999)) + np.sqrt(r) * norm.ppf(CONFIDENCE)) / np.sqrt(1 - r)
        )
        k = (lgd * cond - p * lgd) * (1 + (np.asarray(m, float) - 2.5) * b) / (1 - 1.5 * b)
    return np.where(p >= 1.0, 0.0, np.clip(k, 0, None))


def risk_weight(pd_, lgd, m=2.5, floor: float = PD_FLOOR) -> np.ndarray:
    return 12.5 * irb_k(pd_, lgd, m, floor)


def reference_check(tol_pp: float = 0.02) -> pd.DataFrame:
    t = pd.DataFrame({"pd": list(REFERENCE_RW), "bcbs_rw_pct": list(REFERENCE_RW.values())})
    t["computed_rw_pct"] = 100 * risk_weight(t.pd.to_numpy(), 0.45, 2.5, floor=0.0)
    t["diff_pp"] = (t.computed_rw_pct - t.bcbs_rw_pct).abs()
    t["pass"] = t.diff_pp <= tol_pp
    return t


# ------------------------------------------------------------------ Vasicek stress
def conditional_pd(pd_, z, rho) -> np.ndarray:
    p = np.clip(np.asarray(pd_, float), 1e-12, 1 - 1e-12)
    r = np.asarray(rho, float)
    return norm.cdf((norm.ppf(p) - np.sqrt(r) * np.asarray(z, float)) / np.sqrt(1 - r))


def z_for_pd_ratio(pd_, rho: float, target_ratio: float, lo: float = -8.0, hi: float = 8.0) -> float:
    """Factor z at which the mean conditional PD of the book equals target_ratio x its mean through-the-cycle
    PD.
    """
    p = np.asarray(pd_, float)
    base = p.mean()
    f = lambda z: conditional_pd(p, z, rho).mean() / base - target_ratio
    a, b = lo, hi
    if f(a) * f(b) > 0:
        return float("nan")
    for _ in range(200):
        mid = 0.5 * (a + b)
        if f(a) * f(mid) <= 0:
            b = mid
        else:
            a = mid
    return 0.5 * (a + b)


def scenario_metrics(
    book: pd.DataFrame,
    z: float,
    rho: float,
    lgd_el: float,
    lgd_cap: float,
    ead_col: str = "ead",
    pd_col: str = "pd_ttc",
    pd_cap_col: str = "pd_reg",
    m: float = 2.5,
) -> dict:
    """One-year stressed expected loss (point-in-time PD at z) and stressed RWA (capital PD shifted by the
    same z).
    """
    pd_s = conditional_pd(book[pd_col].to_numpy(float), z, rho)
    pd_cap_s = conditional_pd(book[pd_cap_col].to_numpy(float), z, rho)
    ead = book[ead_col].to_numpy(float)
    el = float((pd_s * lgd_el * ead).sum())
    rwa = float((risk_weight(pd_cap_s, lgd_cap, m) * ead).sum())
    return {
        "z": float(z),
        "mean_pd": float(pd_s.mean()),
        "expected_loss": el,
        "rwa": rwa,
        "capital_k": rwa / 12.5,
        "defaults_expected": float(pd_s.sum()),
    }


def cet1_ratio(cet1_start: float, el_scenario: float, el_covered: float, rwa_scenario: float) -> float:
    """CET1 ratio after one stressed year: losses above the covered (provisioned / priced) expected loss
    reduce CET1.
    """
    return (cet1_start - max(0.0, el_scenario - el_covered)) / rwa_scenario


def reverse_stress(
    book, rho, lgd_el, lgd_cap, cet1_start, el_covered, trigger, lo=-8.0, hi=3.0, **kw
) -> dict:
    """Factor z* at which the CET1 ratio falls to the trigger; annual probability = Phi(z*)."""
    g = (
        lambda z: cet1_ratio(
            cet1_start,
            *(lambda s: (s["expected_loss"], el_covered, s["rwa"]))(
                scenario_metrics(book, z, rho, lgd_el, lgd_cap, **kw)
            ),
        )
        - trigger
    )
    a, b = lo, hi
    if g(a) > 0:
        return {
            "z": float("nan"),
            "probability": 0.0,
            "note": f"CET1 stays above the trigger even at z = {lo}",
        }
    if g(b) < 0:
        return {"z": float("nan"), "probability": 1.0, "note": f"CET1 is below the trigger even at z = {hi}"}
    for _ in range(200):
        mid = 0.5 * (a + b)
        if g(mid) < 0:
            a = mid
        else:
            b = mid
    z = 0.5 * (a + b)
    return {"z": float(z), "probability": float(norm.cdf(z)), "note": ""}


# ------------------------------------------------------------------ Monte Carlo loss distribution
def mc_losses(
    n_g, pd_g, lgd: float, ead: float, n_scen: int, seed: int, bernoulli: bool = True, chunk: int = 50_000
):
    """Single-factor Vasicek portfolio loss per scenario for homogeneous groups (count n_g, PD pd_g, Basel R).
    bernoulli=False: infinite-granularity (conditional expected) loss - the IRB closed form's own assumption.
    """
    n_g = np.asarray(n_g, np.int64)
    pd_g = np.asarray(pd_g, float)
    r_g = asset_correlation(pd_g)
    rng = np.random.default_rng(seed)
    out = np.empty(n_scen, float)
    for s in range(0, n_scen, chunk):
        k = min(chunk, n_scen - s)
        x = rng.standard_normal(k)  # systematic factor (x < 0 = bad year)
        cpd = norm.cdf(
            (norm.ppf(pd_g)[None, :] - np.sqrt(r_g)[None, :] * x[:, None]) / np.sqrt(1 - r_g)[None, :]
        )
        if bernoulli:
            d = rng.binomial(n_g[None, :].repeat(k, 0), cpd)
            out[s : s + k] = d.sum(1) * lgd * ead
        else:
            out[s : s + k] = (cpd * n_g[None, :]).sum(1) * lgd * ead
    return out


def closed_form_unexpected(n_g, pd_g, lgd: float, ead: float) -> float:
    """IRB unexpected loss without the maturity adjustment: sum EAD x LGD x (conditional PD at 99.9% - PD)."""
    p = np.asarray(pd_g, float)
    r = asset_correlation(p)
    cond = norm.cdf((norm.ppf(p) + np.sqrt(r) * norm.ppf(CONFIDENCE)) / np.sqrt(1 - r))
    return float((np.asarray(n_g) * ead * lgd * (cond - p)).sum())


def default_count_interval(n_g, pd_g, rho_g, q=(0.005, 0.995), n_scen: int = 200_000, seed: int = 7) -> tuple:
    """Vasicek predictive interval for the yearly default count of a book (binomial mixture)."""
    n_g, pd_g = np.asarray(n_g, np.int64), np.asarray(pd_g, float)
    r = np.asarray(rho_g, float) * np.ones_like(pd_g)
    rng = np.random.default_rng(seed)
    x = rng.standard_normal(n_scen)
    cpd = norm.cdf((norm.ppf(pd_g)[None, :] - np.sqrt(r)[None, :] * x[:, None]) / np.sqrt(1 - r)[None, :])
    d = rng.binomial(n_g[None, :].repeat(n_scen, 0), cpd).sum(1)
    return tuple(float(np.quantile(d, qq)) for qq in q)


# ------------------------------------------------------------------ SBA real-loan downturn replay
def sba_annual_rates(d: pd.DataFrame, years) -> pd.DataFrame:
    """Annual charge-off rate of SBA 7(a) loans: charged off in year t / loans active on 1 January of t.
    Active = disbursed, approved before t, and not yet paid in full or charged off before t."""
    appr = d.approval_date.dt.year.to_numpy()
    end = np.where(
        d.loan_status.to_numpy() == "PIF",
        d.paid_in_full_date.dt.year.fillna(9999).to_numpy(),
        np.where(
            d.loan_status.to_numpy() == "CHGOFF", d.charge_off_date.dt.year.fillna(9999).to_numpy(), 9999
        ),
    )
    co_y = np.where(d.loan_status.to_numpy() == "CHGOFF", d.charge_off_date.dt.year.fillna(0).to_numpy(), 0)
    disb = d.disbursed.to_numpy() == 1
    rows = []
    for t in years:
        active = disb & (appr < t) & (end >= t)
        rows.append(
            {
                "year": int(t),
                "active_loans": int(active.sum()),
                "charged_off": int((active & (co_y == t)).sum()),
            }
        )
    out = pd.DataFrame(rows)
    out["rate_pct"] = 100 * out.charged_off / out.active_loans.clip(lower=1)
    return out


# ------------------------------------------------------------------ fingerprints
def content_fingerprint(obj: dict) -> str:
    m = {k: v for k, v in obj.items() if k not in ("created_utc", "content_sha256", "seconds")}
    return hashlib.sha256(json.dumps(m, sort_keys=True, default=str).encode()).hexdigest()


def load_model(project_root: Path) -> dict:
    m = json.loads((Path(project_root) / MODEL_REL).read_text(encoding="utf-8"))
    if content_fingerprint(m) != m.get("content_sha256"):
        raise RuntimeError(
            "capital_model.json content does not match its stored fingerprint - edited after BP6_02."
        )
    return m


def frame_fingerprint(df: pd.DataFrame) -> str:
    """Content fingerprint of a table, independent of file timestamps and compression."""
    h = hashlib.sha256("|".join(map(str, df.columns)).encode())
    h.update(pd.util.hash_pandas_object(df.reset_index(drop=True), index=False).to_numpy().tobytes())
    return h.hexdigest()


# ----------------------------------------------- capital model build (BP6_02 engine; BP6_03 rebuilds with it)
def _r10(v):
    return round(float(v), 10)


def build_model(perf: pd.DataFrame, policy: dict, cycle: pd.DataFrame) -> tuple:
    """Re-performs the BP6_02 capital and stress engine step by step (same operations, same order) and returns
    (model dict without content_sha256 / created_utc, tables). perf: performing book with fiscal_year, grade,
    grade_label,
    pd_ttc, pd_reg, ead - in the BP6_02 row order."""
    cr, de, lock = policy["criteria"], policy["criteria"]["definitions"], policy["inputs_lock"]
    rho, lgd_lr, lgd_dt = float(lock["bp3_rho"]), float(lock["lgd_long_run"]), float(lock["lgd_downturn"])
    lgd_f, m = float(de["lgd_firb"]), float(de["maturity_years"])
    floor, sa = float(de["output_floor"]), float(de["sa_risk_weight"])
    c0, trig = float(de["cet1_start"]), float(de["cet1_trigger"])
    ead_each = float(policy["ead_each_usd"])
    adverse = {"downside", "severe", "sba_replay", "basel_99_9"}
    scen = pd.DataFrame(policy["scenarios"])[["scenario", "source", "z"]]
    years = [int(y) for y in sorted(perf.fiscal_year.unique())]
    grades = (
        perf.groupby(["grade", "grade_label"])
        .agg(companies=("ead", "size"), pd_ttc=("pd_ttc", "first"), pd_reg=("pd_reg", "first"))
        .reset_index()
        .sort_values("grade")
        .reset_index(drop=True)
    )
    grades["asset_correlation_R"] = asset_correlation(np.maximum(grades.pd_reg, PD_FLOOR))
    for tag, lgd in (("firb", lgd_f), ("airb", lgd_dt)):
        grades[f"k_{tag}"] = irb_k(grades.pd_reg, lgd, m)
        grades[f"rw_{tag}"] = risk_weight(grades.pd_reg, lgd, m)
    grades["el_rate_ttc"] = grades.pd_ttc * lgd_lr
    grades["capital_per_1m_airb_usd"] = 1e6 * grades.k_airb
    grades["capital_per_1m_firb_usd"] = 1e6 * grades.k_firb

    def book_capital(df):
        e = float(df.ead.sum())
        rwa_f = float((risk_weight(df.pd_reg, lgd_f, m) * df.ead).sum())
        rwa_a = float((risk_weight(df.pd_reg, lgd_dt, m) * df.ead).sum())
        fl = floor * sa * e
        return {
            "companies": len(df),
            "exposure_usd": e,
            "el_ttc_usd": float((df.pd_ttc * lgd_lr * df.ead).sum()),
            "rwa_sa_usd": sa * e,
            "rwa_firb_usd": rwa_f,
            "rwa_firb_floored_usd": max(rwa_f, fl),
            "rwa_airb_usd": rwa_a,
            "rwa_airb_floored_usd": max(rwa_a, fl),
            "airb_floor_binds": rwa_a < fl,
        }

    base = pd.DataFrame([{"fiscal_year": y, **book_capital(perf[perf.fiscal_year == y])} for y in years])
    base["cet1_start_usd"] = c0 * base.rwa_airb_floored_usd
    base["capital_k_airb_usd"] = base.rwa_airb_floored_usd / 12.5
    avgb = base.drop(columns=["fiscal_year", "airb_floor_binds"]).mean()
    mc = cr["monte_carlo"]
    n_scen, seed = int(mc["scenarios"]), int(mc["seed"])
    rows = []
    for y in years:
        g = perf[perf.fiscal_year == y].groupby("grade").agg(n=("ead", "size"), p=("pd_reg", "first"))
        p = np.maximum(g.p.to_numpy(), PD_FLOOR)
        el = float((g.n.to_numpy() * p).sum() * lgd_dt * ead_each)
        cf = closed_form_unexpected(g.n, p, lgd_dt, ead_each)
        inf = mc_losses(g.n, p, lgd_dt, ead_each, n_scen, seed, bernoulli=False)
        ber = mc_losses(g.n, p, lgd_dt, ead_each, n_scen, seed, bernoulli=True)
        q_inf, q_ber = float(np.quantile(inf, CONFIDENCE)), float(np.quantile(ber, CONFIDENCE))
        rows.append(
            {
                "fiscal_year": y,
                "closed_form_ul_usd": cf,
                "mc_infinite_ul_usd": q_inf - el,
                "mc_bernoulli_ul_usd": q_ber - el,
                "expected_loss_usd": el,
                "mc_mean_vs_el_rel": float(ber.mean()) / el - 1,
            }
        )
    mct = pd.DataFrame(rows)

    def stress_year(df, z, lgd_el, cet1_start, el_cov):
        s = scenario_metrics(df, z, rho, lgd_el, lgd_dt, m=m)
        fl = floor * sa * float(df.ead.sum())
        rwa = max(s["rwa"], fl)
        loss_over = max(0.0, s["expected_loss"] - el_cov)
        return {
            "expected_loss_usd": s["expected_loss"],
            "loss_above_ttc_el_usd": loss_over,
            "rwa_usd": rwa,
            "cet1_ratio": (cet1_start - loss_over) / rwa,
        }

    st = []
    for r in scen.itertuples():
        lgd_el = lgd_dt if r.scenario in adverse else lgd_lr
        for b in base.itertuples():
            st.append(
                {
                    "scenario": r.scenario,
                    "z": r.z,
                    "fiscal_year": b.fiscal_year,
                    **stress_year(
                        perf[perf.fiscal_year == b.fiscal_year], r.z, lgd_el, b.cet1_start_usd, b.el_ttc_usd
                    ),
                }
            )
    st = pd.DataFrame(st)
    num = ["z", "expected_loss_usd", "loss_above_ttc_el_usd", "rwa_usd", "cet1_ratio"]
    sta = st.groupby("scenario", sort=False)[num].mean().reset_index()
    sta["cet1_ratio"] = (avgb.cet1_start_usd - sta.loss_above_ttc_el_usd) / sta.rwa_usd
    sta["cet1_ratio_min_year"] = st.groupby("scenario", sort=False).cet1_ratio.min().to_numpy()
    avg_book = perf.copy()
    avg_book["ead"] = ead_each / len(years)

    def cet1_at(z, migrate=True):
        s = scenario_metrics(avg_book, z, rho, lgd_dt, lgd_dt, m=m)
        fl = floor * sa * float(avg_book.ead.sum())
        rwa = max(s["rwa"] if migrate else float(avgb.rwa_airb_usd), fl)
        return (avgb.cet1_start_usd - max(0.0, s["expected_loss"] - avgb.el_ttc_usd)) / rwa

    def solve(migrate):
        a, b = -8.0, 3.0
        if cet1_at(a, migrate) > trig:
            return float("nan")
        for _ in range(200):
            mid = 0.5 * (a + b)
            a, b = (mid, b) if cet1_at(mid, migrate) < trig else (a, mid)
        return 0.5 * (a + b)

    z_star, z_nm = solve(True), solve(False)
    mu, sd = float(cycle.z.mean()), float(cycle.z.std(ddof=1))
    req = {
        r.scenario: (trig * r.rwa_usd + r.loss_above_ttc_el_usd) / avgb.rwa_airb_floored_usd
        for r in sta.itertuples()
    }
    model = {
        "model_id": policy["model_id"],
        "policy_sha256": policy["criteria_sha256"],
        "inputs_lock": lock,
        "parameters": {
            "rho": rho,
            "lgd_long_run": lgd_lr,
            "lgd_downturn": lgd_dt,
            "lgd_firb": lgd_f,
            "maturity_years": m,
            "output_floor": floor,
            "sa_risk_weight": sa,
            "pd_floor": PD_FLOOR,
            "confidence": CONFIDENCE,
            "cet1_start": c0,
            "cet1_trigger": trig,
            "ead_each_usd": ead_each,
            "adverse_scenarios": sorted(adverse),
            "rwa_migration": "full: regulatory PD moved by the scenario factor",
        },
        "grades": [
            {
                k: (
                    _r10(v)
                    if isinstance(v, (float, np.floating))
                    else (int(v) if isinstance(v, (int, np.integer)) else v)
                )
                for k, v in rec.items()
            }
            for rec in grades.to_dict(orient="records")
        ],
        "baseline_by_year": [
            {
                k: (
                    _r10(v)
                    if isinstance(v, (float, np.floating))
                    else (bool(v) if isinstance(v, (bool, np.bool_)) else int(v))
                )
                for k, v in rec.items()
            }
            for rec in base.to_dict(orient="records")
        ],
        "scenarios": [
            {
                "scenario": r.scenario,
                "z": _r10(r.z),
                "expected_loss_usd": _r10(r.expected_loss_usd),
                "rwa_usd": _r10(r.rwa_usd),
                "loss_above_ttc_el_usd": _r10(r.loss_above_ttc_el_usd),
                "cet1_ratio": _r10(r.cet1_ratio),
                "cet1_ratio_min_year": _r10(r.cet1_ratio_min_year),
            }
            for r in sta.itertuples()
        ],
        "reverse_stress": {
            "z_star": _r10(z_star),
            "probability_phi": _r10(norm.cdf(z_star)),
            "probability_history": _r10(norm.cdf((z_star - mu) / sd)),
            "z_star_no_migration": _r10(z_nm) if np.isfinite(z_nm) else None,
            "required_cet1_start": {k: _r10(v) for k, v in req.items()},
        },
        "monte_carlo": [
            {
                "fiscal_year": int(r.fiscal_year),
                "closed_form_ul_usd": _r10(r.closed_form_ul_usd),
                "mc_infinite_ul_usd": _r10(r.mc_infinite_ul_usd),
                "mc_bernoulli_ul_usd": _r10(r.mc_bernoulli_ul_usd),
            }
            for r in mct.itertuples()
        ],
    }
    return model, {
        "grades": grades,
        "baseline": base,
        "monte_carlo": mct,
        "stress_by_year": st,
        "stress_average": sta,
    }


# -------------------------------------------- capital service helper (services/bp6_capital and BP6_03 parity)
SERVICE_FIELDS = ("obligor_id", "grade", "pd_ttc", "pd_reg", "ead", "lgd", "maturity", "approach")
SCALE_REL = Path("BP2_Rating_Master_Scale_Calibration") / "artifacts" / "BP2_02_master_scale.csv"


def load_grade_pds(project_root: Path, model: dict, tol: float = 1e-9) -> dict:
    """Full-precision grade PDs from the BP2 master scale (source of truth). The capital model stores them
    rounded to
    10 decimals for a byte-identical rebuild; the scale must agree with the model within `tol` or this raises.
    """
    sc = pd.read_csv(Path(project_root) / SCALE_REL).set_index("label")
    out = {}
    for g in model["grades"]:
        r = sc.loc[g["grade_label"]]
        if (
            abs(float(r.pd_best_estimate) - g["pd_ttc"]) > tol
            or abs(float(r.pd_regulatory) - g["pd_reg"]) > tol
        ):
            raise RuntimeError(
                f"BP2 master scale differs from the capital model for {g['grade_label']} - re-run "
                f"BP6_01/BP6_02."
            )
        out[g["grade_label"]] = {"pd_ttc": float(r.pd_best_estimate), "pd_reg": float(r.pd_regulatory)}
    return out


def obligor_capital(model: dict, rows: list, grade_pds: dict | None = None) -> list:
    """Capital, expected loss and scenario PDs for obligors given by grade or by their own PDs. grade_pds:
    full-precision
    grade PDs (load_grade_pds); without it the model's stored grade PDs (rounded to 10 decimals) are used."""
    p = model["parameters"]
    gt = grade_pds or {g["grade_label"]: g for g in model["grades"]}
    out = []
    pd_ttc, pd_reg, lgd, mat, ead = [], [], [], [], []
    for r in rows:
        if r.get("grade") is not None:
            g = gt[r["grade"]]
            pd_ttc.append(g["pd_ttc"])
            pd_reg.append(g["pd_reg"])
        else:
            pd_reg.append(float(r["pd_reg"]))
            pd_ttc.append(float(r["pd_ttc"]) if r.get("pd_ttc") is not None else float(r["pd_reg"]))
        appr = r.get("approach") or "airb"
        lgd.append(
            float(r["lgd"])
            if r.get("lgd") is not None
            else (p["lgd_downturn"] if appr == "airb" else p["lgd_firb"])
        )
        mat.append(float(r["maturity"]) if r.get("maturity") is not None else p["maturity_years"])
        ead.append(float(r["ead"]))
    pd_ttc, pd_reg, lgd, mat, ead = map(np.asarray, (pd_ttc, pd_reg, lgd, mat, ead))
    k = np.array([float(irb_k(pd_reg[i], lgd[i], mat[i])) for i in range(len(rows))])
    rw = 12.5 * k
    el = pd_ttc * p["lgd_long_run"] * ead
    scen = {s["scenario"]: s["z"] for s in model["scenarios"]}
    pit = {s: conditional_pd(pd_ttc, z, p["rho"]) for s, z in scen.items()}
    adverse = set(p["adverse_scenarios"])
    for i, r in enumerate(rows):
        out.append(
            {
                "obligor_id": r["obligor_id"],
                "grade": r.get("grade"),
                "pd_ttc": float(pd_ttc[i]),
                "pd_reg": float(pd_reg[i]),
                "lgd": float(lgd[i]),
                "maturity": float(mat[i]),
                "approach": r.get("approach") or "airb",
                "risk_weight": float(rw[i]),
                "capital_k": float(k[i]),
                "rwa_usd": float(rw[i] * ead[i]),
                "capital_usd": float(k[i] * ead[i]),
                "expected_loss_usd": float(el[i]),
                "scenarios": {
                    s: {
                        "pd_point_in_time": float(pit[s][i]),
                        "expected_loss_usd": float(
                            pit[s][i] * (p["lgd_downturn"] if s in adverse else p["lgd_long_run"]) * ead[i]
                        ),
                    }
                    for s in scen
                },
            }
        )
    return out
