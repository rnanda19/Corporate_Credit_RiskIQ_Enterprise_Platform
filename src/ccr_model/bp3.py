"""BP3 IFRS 9 / CECL Expected Credit Loss - shared library.

Used by the BP3 notebooks, the tests and the ECL engine, so term structures, the credit-cycle scenarios,
staging and
expected-credit-loss arithmetic are identical everywhere. Uses only the project dataset (Lombardo et al.
2022): the
credit cycle comes from the dataset's own yearly default rates (Vasicek single-factor model), not from
external data.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ccr_model import bp1, bp2

POLICY_REL = Path("BP3_IFRS9_CECL_Expected_Credit_Loss") / "config" / "bp3_policy.json"
MODEL_REL = Path("BP3_IFRS9_CECL_Expected_Credit_Loss") / "models" / "ecl_model.json"
TERM_STRUCTURES = ("constant_hazard", "cohort_ratio", "markov_anchored")


# ------------------------------------------------------------------ policy
def load_policy(project_root: Path, expected_sha256: str | None = None) -> dict:
    p = Path(project_root) / POLICY_REL
    policy = json.loads(p.read_text(encoding="utf-8"))
    actual = bp1.criteria_hash(policy["criteria"])
    if actual != policy["criteria_sha256"]:
        raise RuntimeError(
            "bp3_policy.json criteria do not match their stored SHA-256 - edited after freezing. "
            "Re-run BP3_01."
        )
    if expected_sha256 and not actual.startswith(expected_sha256):
        raise RuntimeError(f"BP3 policy SHA-256 {actual[:16]} is not the expected {expected_sha256[:16]}.")
    return policy


# ------------------------------------------------------------------ Vasicek single-factor model
def _ppf(p):
    from scipy.stats import norm

    return norm.ppf(np.clip(np.asarray(p, dtype=float), 1e-12, 1 - 1e-12))


def _cdf(x):
    from scipy.stats import norm

    return norm.cdf(np.asarray(x, dtype=float))


def basel_rho(pd_) -> np.ndarray:
    """Basel CRE31 corporate asset correlation for a PD (no SME adjustment)."""
    p = np.asarray(pd_, dtype=float)
    w = (1 - np.exp(-50 * p)) / (1 - np.exp(-50))
    return 0.12 * w + 0.24 * (1 - w)


def implied_z(dr_year, pd_ttc: float, rho: float) -> np.ndarray:
    """Systematic factor Z_t implied by a yearly default rate:
    DR_t = Phi((Phi^-1(PD) - sqrt(rho) Z_t) / sqrt(1 - rho)). Positive Z = benign year, negative = stressed.
    """
    return (_ppf(pd_ttc) - np.sqrt(1 - rho) * _ppf(dr_year)) / np.sqrt(rho)


def conditional_pd(pd_ttc, z, rho=None):
    """Point-in-time PD given the systematic factor z (Vasicek); rho defaults to the Basel corporate
    correlation."""
    p = np.asarray(pd_ttc, dtype=float)
    r = basel_rho(p) if rho is None else np.asarray(rho, dtype=float)
    return _cdf((_ppf(p) - np.sqrt(r) * np.asarray(z, dtype=float)) / np.sqrt(1 - r))


def scenario_z(z_hist, rules: dict) -> dict:
    """Scenario factor values from the historical Z series: rule 'min', 'max' or a percentile ('p20',
    'p50', ...)."""
    z = np.asarray(z_hist, dtype=float)
    out = {}
    for name, rule in rules.items():
        if rule == "min":
            out[name] = float(z.min())
        elif rule == "max":
            out[name] = float(z.max())
        elif str(rule).startswith("p"):
            out[name] = float(np.percentile(z, float(rule[1:])))
        else:
            raise ValueError(f"unknown scenario rule {rule}")
    return out


def z_path(z_scn: float, z_long_run: float, horizon: int, rs_years: int, reversion_years: int) -> np.ndarray:
    """Factor path per year: scenario value for the reasonable-and-supportable period, then straight-line
    reversion
    to the long-run value over reversion_years, then the long-run value."""
    path = np.empty(horizon)
    for h in range(1, horizon + 1):
        if h <= rs_years:
            path[h - 1] = z_scn
        elif h <= rs_years + reversion_years:
            w = (h - rs_years) / (reversion_years + 1)
            path[h - 1] = (1 - w) * z_scn + w * z_long_run
        else:
            path[h - 1] = z_long_run
    return path


# ---------------------------------------------------------- term structures (cumulative PD, grade x horizon)
def marginal_from_cumulative(cum: np.ndarray) -> np.ndarray:
    """Marginal (unconditional) default probability per year from cumulative PDs along the last axis."""
    c = np.asarray(cum, dtype=float)
    return np.diff(np.concatenate([np.zeros(c.shape[:-1] + (1,)), c], axis=-1), axis=-1)


def hazards_from_cumulative(cum: np.ndarray) -> np.ndarray:
    """Conditional (hazard) default probability per year given survival to the start of the year."""
    c = np.asarray(cum, dtype=float)
    surv_prev = 1 - np.concatenate([np.zeros(c.shape[:-1] + (1,)), c[..., :-1]], axis=-1)
    return np.clip(marginal_from_cumulative(c) / np.maximum(surv_prev, 1e-12), 0, 1)


def cumulative_from_hazards(hz: np.ndarray) -> np.ndarray:
    return 1 - np.cumprod(1 - np.asarray(hz, dtype=float), axis=-1)


def make_monotone(cum: np.ndarray) -> np.ndarray:
    """Non-decreasing in horizon (cumulative) and across grades (rows), capped at 99.9%."""
    c = np.maximum.accumulate(np.asarray(cum, dtype=float), axis=1)
    c = np.maximum.accumulate(c, axis=0)
    return np.minimum(c, 0.999)


def constant_hazard(grade_pd: np.ndarray, horizon: int) -> np.ndarray:
    """cum(g, h) = 1 - (1 - PD_g)^h: the 1-year grade PD repeated every year (no migration)."""
    p = np.asarray(grade_pd, dtype=float)[:, None]
    return 1 - (1 - p) ** np.arange(1, horizon + 1)[None, :]


def cohort_table(
    frame: pd.DataFrame, grade_col: str, n_grades: int, horizons=(1, 2, 3), window="win_{h}y"
) -> pd.DataFrame:
    """Observed cumulative defaults by grade and horizon, using only rows whose h-year window closes inside
    the data
    (column window.format(h=h) == 1, BP1 horizon rule: fiscal_year + h <= data end year) and target_{h}y."""
    out = []
    for h in horizons:
        m = frame[window.format(h=h)].to_numpy() == 1
        g = frame.loc[m, grade_col].to_numpy().astype(int)
        y = frame.loc[m, f"target_{h}y"].to_numpy().astype(int)
        n = np.bincount(g - 1, minlength=n_grades)[:n_grades]
        d = np.bincount(g - 1, weights=y, minlength=n_grades)[:n_grades]
        out.append(
            pd.DataFrame(
                {"grade": np.arange(1, n_grades + 1), "horizon": h, "rows": n, "defaults": d.astype(int)}
            )
        )
    t = pd.concat(out, ignore_index=True)
    t["cum_dr"] = t.defaults / t.rows.replace(0, np.nan)
    return t


def cohort_ratio(cohort: pd.DataFrame, grade_pd: np.ndarray, horizon: int) -> np.ndarray:
    """Empirical shape, BP2 level: Jeffreys cumulative default rate per grade and horizon made monotone;
    each grade's
    curve rescaled so that year 1 equals the BP2 grade PD. Horizons beyond the data repeat the last
    observed hazard.
    """
    n_g = len(grade_pd)
    hmax = int(cohort.horizon.max())
    emp = np.full((n_g, hmax), np.nan)
    for r in cohort.itertuples():
        if r.rows > 0:
            emp[r.grade - 1, r.horizon - 1] = (r.defaults + 0.5) / (r.rows + 1)
    # grades without data borrow the shape of the nearest populated grade
    ok = ~np.isnan(emp).any(axis=1)
    if not ok.any():
        return constant_hazard(grade_pd, horizon)
    idx = np.flatnonzero(ok)
    for g in range(n_g):
        if not ok[g]:
            emp[g] = emp[idx[np.argmin(np.abs(idx - g))]]
    emp = np.maximum.accumulate(emp, axis=1)
    hz = hazards_from_cumulative(emp)
    ratio = hz / np.maximum(hz[:, :1], 1e-12)  # hazard shape relative to year 1
    pd1 = np.asarray(grade_pd, dtype=float)[:, None]
    hz_full = np.empty((n_g, horizon))
    for h in range(horizon):
        hz_full[:, h] = (pd1[:, 0] * ratio[:, min(h, hmax - 1)]).clip(0, 0.999)
    return make_monotone(cumulative_from_hazards(hz_full))


def transition_counts(
    frame: pd.DataFrame,
    n_grades: int,
    id_col="obligor_id",
    year_col="fiscal_year",
    grade_col="grade",
    default_col="default_1y",
) -> np.ndarray:
    """One-year transition counts, n_grades x (n_grades + 1); the last column is default (D). A row that
    defaults
    within a year goes to D; otherwise the obligor's grade next year (rows without a next year are not
    counted).
    """
    f = frame[[id_col, year_col, grade_col, default_col]].sort_values([id_col, year_col], kind="mergesort")
    nxt = f.groupby(id_col, sort=False).shift(-1)
    g = f[grade_col].to_numpy().astype(int)
    d = f[default_col].to_numpy().astype(int) == 1
    has_next = (nxt[year_col] == f[year_col] + 1).to_numpy()
    cnt = np.zeros((n_grades, n_grades + 1))
    np.add.at(cnt, (g[d] - 1, np.full(d.sum(), n_grades)), 1)
    m = (~d) & has_next
    np.add.at(cnt, (g[m] - 1, nxt[grade_col].to_numpy()[m].astype(int) - 1), 1)
    return cnt


def markov_anchored(counts: np.ndarray, grade_pd: np.ndarray, horizon: int, prior: float = 0.5) -> np.ndarray:
    """Markov chain on grades with an absorbing default state. Survivor transitions from the observed counts
    (+ prior per cell), the default column set to the BP2 grade PD, so year 1 equals the master scale exactly.
    """
    n = len(grade_pd)
    surv = counts[:, :n] + prior
    surv = surv / surv.sum(axis=1, keepdims=True)
    p = np.asarray(grade_pd, dtype=float)
    M = np.zeros((n + 1, n + 1))
    M[:n, :n] = surv * (1 - p)[:, None]
    M[:n, n] = p
    M[n, n] = 1.0
    cum = np.empty((n, horizon))
    P = np.eye(n + 1)
    for h in range(horizon):
        P = P @ M
        cum[:, h] = P[:n, n]
    return make_monotone(cum)


def term_structure(
    method: str,
    grade_pd: np.ndarray,
    horizon: int,
    cohort: pd.DataFrame | None = None,
    counts: np.ndarray | None = None,
) -> np.ndarray:
    if method == "constant_hazard":
        return make_monotone(constant_hazard(grade_pd, horizon))
    if method == "cohort_ratio":
        return cohort_ratio(cohort, grade_pd, horizon)
    if method == "markov_anchored":
        return markov_anchored(counts, grade_pd, horizon)
    raise ValueError(f"unknown term structure {method}")


def reversion_weights(horizon: int, rs_years: int, reversion_years: int) -> np.ndarray:
    """Weight of the scenario per year: 1 in the reasonable-and-supportable period, then straight-line down
    to 0 over the reversion period, then 0 (fully back to the long-run, through-the-cycle loss rate)."""
    w = np.zeros(horizon)
    for h in range(1, horizon + 1):
        if h <= rs_years:
            w[h - 1] = 1.0
        elif h <= rs_years + reversion_years:
            w[h - 1] = 1 - (h - rs_years) / (reversion_years + 1)
    return w


def scenario_term_structure(cum: np.ndarray, z_scn: float, rs_years: int, reversion_years: int) -> np.ndarray:
    """Scenario term structure with loss-rate reversion: each year's hazard is the Vasicek point-in-time
    hazard at the scenario factor, blended straight-line back to the through-the-cycle hazard
    (CECL ASC 326-20-30-9 reversion to historical loss information; IFRS 9 B5.5.50)."""
    hz = hazards_from_cumulative(cum)
    w = reversion_weights(hz.shape[1], rs_years, reversion_years)[None, :]
    hz_s = w * conditional_pd(hz, z_scn) + (1 - w) * hz
    return make_monotone(cumulative_from_hazards(np.clip(hz_s, 0, 0.999)))


def conditional_term_structure(cum: np.ndarray, zpath: np.ndarray) -> np.ndarray:
    """Scenario term structure: each year's TTC hazard is moved with the Vasicek formula at that year's
    factor."""
    hz = hazards_from_cumulative(cum)
    hz_c = np.column_stack([conditional_pd(hz[:, h], zpath[h]) for h in range(hz.shape[1])])
    return make_monotone(cumulative_from_hazards(hz_c))


# ------------------------------------------------------------------ staging (IFRS 9) and expected credit loss
def stage(
    grade: np.ndarray,
    grade_orig: np.ndarray,
    life_pd: np.ndarray,
    life_pd_orig: np.ndarray,
    rule: dict,
    backstop_grade: int,
    lcr_max_grade: int,
) -> np.ndarray:
    """Stage 1 or 2 for performing exposures (stage 3 = defaulted, not in a performing book).
    rule: {"type": "relative", "multiple": k, "abs_pp": a} | {"type": "notches", "n": n} | {"type":
    "backstop_only"}.
    Stage 2 if the rule fires, or the grade is at or above the backstop grade; the low-credit-risk
    exemption keeps
    grades <= lcr_max_grade in stage 1 unless the backstop fires."""
    g, go = np.asarray(grade, dtype=int), np.asarray(grade_orig, dtype=int)
    if rule["type"] == "relative":
        fire = (life_pd >= rule["multiple"] * life_pd_orig) & (
            life_pd - life_pd_orig >= rule["abs_pp"] / 100.0
        )
    elif rule["type"] == "notches":
        fire = (g - go) >= rule["n"]
    elif rule["type"] == "backstop_only":
        fire = np.zeros(len(g), dtype=bool)
    else:
        raise ValueError(f"unknown SICR rule {rule}")
    fire = fire & (g > lcr_max_grade)
    s2 = fire | (g >= backstop_grade)
    return np.where(s2, 2, 1).astype(np.int8)


def discount_factors(horizon: int, eir: float) -> np.ndarray:
    """Mid-year discounting at the effective interest rate."""
    return (1 + eir) ** -(np.arange(1, horizon + 1) - 0.5)


def ecl(cum_rows: np.ndarray, stage_: np.ndarray, lgd: float, ead: float, eir: float) -> dict:
    """12-month and lifetime ECL per exposure from each exposure's cumulative PD path (rows x horizon).
    IFRS 9: stage 1 = 12-month ECL, stage 2 = lifetime ECL (both discounted at the EIR).
    CECL: lifetime ECL for every exposure, undiscounted (ASC 326 permits a non-discounted method)."""
    marg = marginal_from_cumulative(cum_rows)
    df = discount_factors(marg.shape[1], eir)
    e12 = marg[:, 0] * df[0] * lgd * ead
    elife = (marg * df[None, :]).sum(axis=1) * lgd * ead
    ecl_ifrs9 = np.where(np.asarray(stage_) == 2, elife, e12)
    cecl = marg.sum(axis=1) * lgd * ead
    return {"ecl_12m": e12, "ecl_lifetime": elife, "ecl_ifrs9": ecl_ifrs9, "cecl": cecl}


def overdispersion(yearly_defaults, yearly_rows) -> float:
    """Pearson dispersion of yearly default counts around the pooled rate (>= 1). Measures how much more
    the default
    count varies from year to year than independent (binomial) defaults would - the credit cycle."""
    d = np.asarray(yearly_defaults, dtype=float)
    n = np.asarray(yearly_rows, dtype=float)
    p = d.sum() / n.sum()
    chi2 = float((((d - n * p) ** 2) / np.maximum(n * p * (1 - p), 1e-12)).sum())
    return max(1.0, chi2 / max(len(d) - 1, 1))


def defaults_interval_od(pd_, phi: float, z: float = 1.96) -> tuple[float, float, float]:
    """Expected defaults and a 95% interval widened for credit-cycle correlation: variance = phi x binomial
    variance,
    with phi measured on development years (overdispersion)."""
    p = np.asarray(pd_, dtype=float)
    mu = float(p.sum())
    sd = float(np.sqrt(phi * (p * (1 - p)).sum()))
    return mu, max(0.0, mu - z * sd), mu + z * sd


def log_loss(y, p) -> float:
    p = np.clip(np.asarray(p, dtype=float), 1e-9, 1 - 1e-9)
    y = np.asarray(y, dtype=float)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def structure_checks(cum: np.ndarray) -> dict:
    c = np.asarray(cum, dtype=float)
    return {
        "monotone_in_horizon": bool((np.diff(c, axis=1) >= -1e-12).all()),
        "monotone_across_grades": bool((np.diff(c, axis=0) >= -1e-12).all()),
        "within_0_1": bool(((c >= 0) & (c <= 1)).all()),
    }


def grade_test_99(defaults, rows, pd_) -> np.ndarray:
    """One-sided exact binomial p-value for under-estimation (same test as BP2)."""
    return bp2.binomial_test_p(np.asarray(defaults), np.asarray(rows), np.asarray(pd_))


# ------------------------------------------------------------------ ECL model record and engine
def model_sha256(model: dict) -> str:
    import hashlib

    core = {k: model[k] for k in ("term_structure", "cum_ttc", "scenarios", "sicr", "params")}
    return hashlib.sha256(json.dumps(core, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def build_model(
    term_structure: str,
    cum_ttc: np.ndarray,
    scenarios: dict,
    sicr: dict,
    params: dict,
    meta: dict | None = None,
) -> dict:
    """ECL model record.
    scenarios: {name: {"z": float, "weight": float, "cum": matrix}}
    sicr: {"name", "rule", "backstop_grade", "lcr_max_grade"}
    params: {"lgd", "ead", "eir", "horizon", "rs_years", "reversion_years"}
    """
    m = {
        "term_structure": term_structure,
        "cum_ttc": np.asarray(cum_ttc, dtype=float).round(12).tolist(),
        "scenarios": {
            k: {
                "z": float(v["z"]),
                "weight": float(v["weight"]),
                "cum": np.asarray(v["cum"], dtype=float).round(12).tolist(),
            }
            for k, v in scenarios.items()
        },
        "sicr": sicr,
        "params": params,
    }
    if meta:
        m.update(meta)
    m["model_sha256"] = model_sha256(m)
    return m


def load_model(project_root: Path) -> dict:
    m = json.loads((Path(project_root) / MODEL_REL).read_text(encoding="utf-8"))
    if model_sha256(m) != m.get("model_sha256"):
        raise RuntimeError(
            "ecl_model.json was edited after BP3_02 saved it (SHA-256 mismatch). Re-run BP3_02."
        )
    return m


def ecl_engine(model: dict, grade: np.ndarray, grade_orig: np.ndarray) -> pd.DataFrame:
    """Stage and ECL for every exposure from the saved model (vectorised): stage from the through-the-cycle
    lifetime PD; 12-month, lifetime, IFRS 9 and CECL ECL per scenario and probability-weighted."""
    g = np.asarray(grade, dtype=int)
    g0 = np.asarray(grade_orig, dtype=int)
    cum = np.asarray(model["cum_ttc"], dtype=float)
    H = cum.shape[1]
    s = model["sicr"]
    st = stage(
        g, g0, cum[g - 1, H - 1], cum[g0 - 1, H - 1], s["rule"], s["backstop_grade"], s["lcr_max_grade"]
    )
    p = model["params"]
    out = {"grade": g, "grade_orig": g0, "stage": st}
    for k in ("ecl_12m", "ecl_lifetime", "ecl_ifrs9", "cecl"):
        out[f"{k}_weighted"] = np.zeros(len(g))
    for name, sc in model["scenarios"].items():
        e = ecl(np.asarray(sc["cum"], dtype=float)[g - 1], st, p["lgd"], p["ead"], p["eir"])
        for k, v in e.items():
            out[f"{k}_{name}"] = v
            out[f"{k}_weighted"] = out[f"{k}_weighted"] + sc["weight"] * v
    return pd.DataFrame(out)
