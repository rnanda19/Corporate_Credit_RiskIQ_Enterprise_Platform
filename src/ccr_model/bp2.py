"""BP2 Rating Master Scale and Calibration - shared library.

One implementation used by BP2_02 (scale build), BP2_03 (validation), BP2_04 (impact), the rating service and
the tests, so grade assignment and grade PDs (probabilities of default) are identical everywhere.

Conventions
-----------
- Grades are numbered 1 (lowest risk) to n (highest risk); "D" is the defaulted grade (PD = 100%).
- A master scale is a list of n-1 increasing PD boundaries; an obligor with PD p gets the grade whose band
  [lower, upper) contains p (the lower bound is inclusive).
- Grade-level tests are ONE-SIDED for under-estimation (the regulatory concern): a small p-value means
  the grade PD is too low for the defaults observed.
Everything is deterministic; nothing is fabricated.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ccr_model import bp1

POLICY_REL = Path("BP2_Rating_Master_Scale_Calibration") / "config" / "bp2_policy.json"
SCALE_REL = Path("BP2_Rating_Master_Scale_Calibration") / "models" / "master_scale.json"


# ------------------------------------------------------------------ policy
def load_policy(project_root: Path, expected_sha256: str | None = None) -> dict:
    """Load the frozen BP2 policy and verify it has not been edited since it was frozen."""
    p = Path(project_root) / POLICY_REL
    policy = json.loads(p.read_text(encoding="utf-8"))
    actual = bp1.criteria_hash(policy["criteria"])
    if actual != policy["criteria_sha256"]:
        raise RuntimeError(
            "bp2_policy.json criteria do not match their stored SHA-256 - the file was edited after "
            "freezing. Re-run BP2_01 to restore it."
        )
    if expected_sha256 and not actual.startswith(expected_sha256):
        raise RuntimeError(f"BP2 policy SHA-256 {actual[:16]} is not the expected {expected_sha256[:16]}.")
    return policy


# ------------------------------------------------------------------ scale construction
def geometric_edges(first_edge: float, ratio: float, n_grades: int) -> list:
    """n_grades - 1 inner boundaries: first_edge * ratio**k, k = 0..n_grades-2."""
    return [float(first_edge * ratio**k) for k in range(n_grades - 1)]


def range_edges(lo: float, hi: float, n_grades: int) -> list:
    """n_grades - 1 inner boundaries spaced geometrically from lo to hi (both included)."""
    return [float(x) for x in np.geomspace(lo, hi, n_grades - 1)]


def assign_grade(pd_: np.ndarray, edges: list) -> np.ndarray:
    """Grade 1..n for each PD (vectorised; lower bound inclusive)."""
    return np.searchsorted(np.asarray(edges, dtype=float), np.asarray(pd_, dtype=float), side="right") + 1


def band_labels(edges: list, floor: float) -> list:
    """Readable PD band of each grade, e.g. '0.10%-0.20%'."""
    e = [floor] + list(edges)
    out = [f"{100 * e[i]:.2f}%-{100 * e[i + 1]:.2f}%" for i in range(len(edges))]
    out.append(f">= {100 * edges[-1]:.2f}%")
    out[0] = f"< {100 * edges[0]:.2f}%"
    return out


def midpoints(edges: list, floor: float) -> np.ndarray:
    """Geometric midpoint of every band; the open top band uses the ratio of the band below it."""
    e = np.asarray(edges, dtype=float)
    lo = np.r_[floor, e]
    ratio_top = e[-1] / e[-2] if len(e) > 1 else 2.0
    hi = np.r_[e, min(0.999, e[-1] * ratio_top)]
    return np.sqrt(lo * hi)


# ------------------------------------------------------------------ grade statistics
def grade_table(grade: np.ndarray, y: np.ndarray, pd_: np.ndarray, n_grades: int) -> pd.DataFrame:
    """Rows, defaults, observed default rate and mean obligor PD for every grade 1..n (empty grades kept)."""
    g = np.asarray(grade, dtype=int)
    yy = np.asarray(y, dtype=float)
    p = np.asarray(pd_, dtype=float)
    rows = np.bincount(g, minlength=n_grades + 1)[1:]
    d = np.bincount(g, weights=yy, minlength=n_grades + 1)[1:]
    sp = np.bincount(g, weights=p, minlength=n_grades + 1)[1:]
    with np.errstate(invalid="ignore", divide="ignore"):
        t = pd.DataFrame(
            {
                "grade": np.arange(1, n_grades + 1),
                "rows": rows.astype(int),
                "defaults": d.astype(int),
                "observed_dr": np.where(rows > 0, d / np.maximum(rows, 1), np.nan),
                "mean_obligor_pd": np.where(rows > 0, sp / np.maximum(rows, 1), np.nan),
            }
        )
    t["share"] = t.rows / max(1, t.rows.sum())
    return t


def jeffreys_posterior_mean(d, n):
    d, n = np.asarray(d, dtype=float), np.asarray(n, dtype=float)
    return (d + 0.5) / (n + 1.0)


def jeffreys_interval(d, n, level: float = 0.95):
    """Equal-tailed Jeffreys interval Beta(d + 1/2, n - d + 1/2); lower = 0 if d = 0, upper = 1 if d = n."""
    from scipy.stats import beta

    d, n = np.asarray(d, dtype=float), np.asarray(n, dtype=float)
    a = (1 - level) / 2
    lo = np.where(d > 0, beta.ppf(a, d + 0.5, n - d + 0.5), 0.0)
    hi = np.where(d < n, beta.ppf(1 - a, d + 0.5, n - d + 0.5), 1.0)
    return lo, hi


def jeffreys_test_p(d, n, pd_):
    """ECB (European Central Bank) Jeffreys test: p = Beta(d + 1/2, n - d + 1/2) CDF at the grade PD.
    H0: the grade PD is not below the true default rate. Small p => PD under-estimates defaults."""
    from scipy.stats import beta

    d, n, p = np.asarray(d, dtype=float), np.asarray(n, dtype=float), np.asarray(pd_, dtype=float)
    return np.where(n > 0, beta.cdf(p, d + 0.5, n - d + 0.5), np.nan)


def binomial_test_p(d, n, pd_):
    """One-sided exact binomial test P(X >= d | n, PD). Small p => PD under-estimates defaults."""
    from scipy.stats import binom

    d, n, p = np.asarray(d), np.asarray(n), np.asarray(pd_, dtype=float)
    return np.where(n > 0, binom.sf(d - 1, n, p), np.nan)


def binomial_over_p(d, n, pd_):
    """One-sided exact binomial test P(X <= d | n, PD). Small p => PD is conservative (over-estimates)."""
    from scipy.stats import binom

    d, n, p = np.asarray(d), np.asarray(n), np.asarray(pd_, dtype=float)
    return np.where(n > 0, binom.cdf(d, n, p), np.nan)


def traffic_light(p_under, amber: float = 0.05, red: float = 0.01) -> np.ndarray:
    """Green when the under-estimation p-value is >= amber, amber between, red below `red`."""
    p = np.asarray(p_under, dtype=float)
    return np.where(np.isnan(p), "n/a", np.where(p < red, "red", np.where(p < amber, "amber", "green")))


def hosmer_lemeshow(d, n, pd_) -> dict:
    """Hosmer-Lemeshow statistic over grades with at least one obligor (dof = groups - 2)."""
    from scipy.stats import chi2

    d, n, p = np.asarray(d, dtype=float), np.asarray(n, dtype=float), np.asarray(pd_, dtype=float)
    m = n > 0
    e = n[m] * p[m]
    stat = float((((d[m] - e) ** 2) / np.maximum(e * (1 - p[m]), 1e-12)).sum())
    dof = max(1, int(m.sum()) - 2)
    return {"statistic": stat, "dof": dof, "p_value": float(chi2.sf(stat, dof))}


def isotonic_increasing(values, weights) -> np.ndarray:
    """Weighted pool-adjacent-violators: the closest non-decreasing sequence (weighted least squares)."""
    v = [float(x) for x in values]
    w = [float(x) for x in weights]
    blocks = []  # [value, weight, count]
    for vi, wi in zip(v, w):
        blocks.append([vi, max(wi, 1e-12), 1])
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            v2, w2, c2 = blocks.pop()
            v1, w1, c1 = blocks.pop()
            blocks.append([(v1 * w1 + v2 * w2) / (w1 + w2), w1 + w2, c1 + c2])
    out = []
    for val, _, c in blocks:
        out += [val] * c
    return np.asarray(out)


def hhi(counts) -> float:
    """Herfindahl-Hirschman index of the grade distribution (sum of squared shares)."""
    c = np.asarray(counts, dtype=float)
    s = c / max(c.sum(), 1.0)
    return float((s**2).sum())


def psi_counts(expected_counts, actual_counts) -> float:
    """Population Stability Index between two grade distributions (counts per grade)."""
    e = np.asarray(expected_counts, dtype=float)
    a = np.asarray(actual_counts, dtype=float)
    pe = e / max(e.sum(), 1.0) + 1e-6
    pa = a / max(a.sum(), 1.0) + 1e-6
    return float(((pa - pe) * np.log(pa / pe)).sum())


def calibration_slope(y, pd_) -> dict:
    """Logistic regression of the default flag on logit(PD) by Newton-Raphson (IRLS), Wald standard errors.
    A perfectly calibrated PD has slope 1 and intercept 0."""
    yy = np.asarray(y, dtype=float)
    z = bp1._logit(pd_)
    X = np.column_stack([np.ones_like(z), z])
    beta = np.array([0.0, 1.0])
    for _ in range(100):
        eta = np.clip(X @ beta, -35, 35)
        mu = 1 / (1 + np.exp(-eta))
        w = np.maximum(mu * (1 - mu), 1e-12)
        H = X.T @ (X * w[:, None])
        g = X.T @ (yy - mu)
        step = np.linalg.solve(H, g)
        beta = beta + step
        if np.max(np.abs(step)) < 1e-10:
            break
    eta = np.clip(X @ beta, -35, 35)
    mu = 1 / (1 + np.exp(-eta))
    H = X.T @ (X * np.maximum(mu * (1 - mu), 1e-12)[:, None])
    se = np.sqrt(np.diag(np.linalg.inv(H)))
    return {
        "intercept": float(beta[0]),
        "slope": float(beta[1]),
        "se_slope": float(se[1]),
        "slope_ci95": [float(beta[1] - 1.96 * se[1]), float(beta[1] + 1.96 * se[1])],
    }


def inversions(observed_dr, min_rows=None, rows=None) -> int:
    """Adjacent grades where the observed default rate falls as risk rises (empty grades skipped)."""
    v = np.asarray(observed_dr, dtype=float)
    keep = ~np.isnan(v)
    if rows is not None and min_rows is not None:
        keep &= np.asarray(rows) >= min_rows
    return int((np.diff(v[keep]) < 0).sum())


# ------------------------------------------------------------------ grade PD estimation
ESTIMATORS = ("empirical_jeffreys", "model_mean", "scale_midpoint")


def estimate_grade_pd(
    method: str,
    grade: np.ndarray,
    y: np.ndarray,
    pd_: np.ndarray,
    edges: list,
    target_mean: float,
    floor: float,
) -> np.ndarray:
    """Grade PD for every grade 1..n.

    empirical_jeffreys : grade default experience - Jeffreys posterior mean (d + 1/2) / (n + 1) per
                         grade, made non-decreasing by weighted isotonic regression, then scaled so the
                         PD averaged over the sample's grade mix equals the long-run average (Basel
                         central tendency), floored.
    model_mean         : mean calibrated obligor PD in the grade (inherits the BP1 calibration), floored;
                         an empty grade takes its band midpoint.
    scale_midpoint     : geometric midpoint of the band (a fixed bank-wide scale, no estimation), floored.
    All results are made non-decreasing across grades.
    """
    n_g = len(edges) + 1
    t = grade_table(grade, y, pd_, n_g)
    mid = midpoints(edges, floor)
    if method == "empirical_jeffreys":
        pop = t.rows.to_numpy() > 0
        if not pop.any():
            return np.maximum.accumulate(np.maximum(mid, floor))
        raw = jeffreys_posterior_mean(t.defaults, t.rows)[pop]
        iso = np.full(n_g, np.nan)
        iso[pop] = isotonic_increasing(raw, t.rows.to_numpy(dtype=float)[pop])
        share = t.rows.to_numpy(dtype=float) / max(1, t.rows.sum())
        k = target_mean / max(float(np.nansum(share * iso)), 1e-12)
        iso = iso * k
        out = _fill_empty(iso, mid)
        out = np.minimum(out, 0.999)
    elif method == "model_mean":
        out = np.where(t.rows > 0, t.mean_obligor_pd.fillna(0.0), mid)
    elif method == "scale_midpoint":
        out = mid.copy()
    else:
        raise ValueError(f"unknown estimator {method}")
    out = np.maximum(np.asarray(out, dtype=float), floor)
    return np.maximum.accumulate(out)


def _fill_empty(est: np.ndarray, mid: np.ndarray) -> np.ndarray:
    """Grades with no obligors carry no default experience: below the first populated grade take
    min(band midpoint, first estimate); between populated grades interpolate geometrically; above the last
    populated grade take max(band midpoint, last estimate)."""
    out = np.asarray(est, dtype=float).copy()
    idx = np.flatnonzero(~np.isnan(out))
    first, last = idx[0], idx[-1]
    for i in range(first):
        out[i] = min(mid[i], out[first])
    for i in range(last + 1, len(out)):
        out[i] = max(mid[i], out[last])
    for a, b in zip(idx[:-1], idx[1:]):
        for i in range(a + 1, b):
            w = (i - a) / (b - a)
            out[i] = float(np.exp((1 - w) * np.log(out[a]) + w * np.log(out[b])))
    return out


def build_scale(
    name: str,
    edges: list,
    grade_pd: np.ndarray,
    reg_factor: float,
    floor: float,
    meta: dict | None = None,
    recalibration: dict | None = None,
) -> dict:
    """Master-scale record: boundaries, best-estimate and regulatory grade PD (x reg_factor), D grade, and
    (policy v1.2.0) the recalibration layer applied to the BP1 PD before grading."""
    labels = band_labels(edges, floor)
    lo = [0.0] + list(edges)
    hi = list(edges) + [1.0]
    grades = []
    for i, p in enumerate(grade_pd):
        grades.append(
            {
                "grade": i + 1,
                "label": f"G{i + 1}",
                "pd_band": labels[i],
                "lower": float(lo[i]),
                "upper": float(hi[i]),
                "pd_best_estimate": float(p),
                "pd_regulatory": float(min(0.999, max(floor, p * reg_factor))),
            }
        )
    grades.append(
        {
            "grade": len(grade_pd) + 1,
            "label": "D",
            "pd_band": "defaulted",
            "lower": 1.0,
            "upper": 1.0,
            "pd_best_estimate": 1.0,
            "pd_regulatory": 1.0,
        }
    )
    s = {
        "name": name,
        "edges": [float(e) for e in edges],
        "n_grades": len(grade_pd),
        "floor": float(floor),
        "reg_factor": float(reg_factor),
        "grades": grades,
    }
    if recalibration and recalibration.get("method", "none") != "none":
        s["recalibration"] = recalibration
    if meta:
        s.update(meta)
    s["scale_sha256"] = scale_sha256(s)
    return s


def scale_sha256(scale: dict) -> str:
    core = {k: scale[k] for k in ("edges", "grades", "floor", "reg_factor", "recalibration") if k in scale}
    return hashlib.sha256(json.dumps(core, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def load_scale(project_root: Path) -> dict:
    s = json.loads((Path(project_root) / SCALE_REL).read_text(encoding="utf-8"))
    if scale_sha256(s) != s.get("scale_sha256"):
        raise RuntimeError(
            "master_scale.json was edited after BP2_02 saved it (SHA-256 mismatch). Re-run BP2_02."
        )
    return s


def apply_scale(pd_: np.ndarray, scale: dict) -> dict:
    """Grade, best-estimate grade PD and regulatory grade PD for each BP1 obligor PD (vectorised).
    A scale with a recalibration layer (policy v1.2.0) grades the recalibrated PD."""
    pr = apply_recalibration(pd_, scale.get("recalibration"))
    g = assign_grade(pr, scale["edges"])
    be = np.array([x["pd_best_estimate"] for x in scale["grades"][: scale["n_grades"]]])
    rg = np.array([x["pd_regulatory"] for x in scale["grades"][: scale["n_grades"]]])
    return {"grade": g, "grade_pd": be[g - 1], "grade_pd_regulatory": rg[g - 1], "pd_recalibrated": pr}


# ------------------------------------------------------------------ recalibration layer (policy v1.2.0)
RECALIBRATIONS = ("none", "logit_linear", "isotonic_binned")


def _logit(p):
    p = np.clip(np.asarray(p, dtype=float), 1e-9, 1 - 1e-9)
    return np.log(p / (1 - p))


def _expit(z):
    return 1.0 / (1.0 + np.exp(-np.asarray(z, dtype=float)))


def _shift_to_mean(z: np.ndarray, target_mean: float) -> float:
    """Constant c such that mean(expit(z + c)) equals target_mean (bisection; monotone in c)."""
    lo, hi = -20.0, 20.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if _expit(z + mid).mean() < target_mean:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def fit_recalibration(
    pd_: np.ndarray,
    y: np.ndarray,
    method: str,
    target_mean: float,
    floor: float,
    n_bins: int = 20,
    min_slope: float = 0.25,
) -> dict:
    """Monotone map from the BP1 best-estimate PD to a recalibrated PD, fitted on development data only.

    none            : identity (the v1.1.0 behaviour).
    logit_linear    : logit(PD') = a + b * logit(PD) by logistic regression (IRLS), intercept then
                      shifted so the sample mean PD' equals the long-run average (central tendency).
    isotonic_binned : equal-count bins on logit(PD); per bin the Jeffreys default rate (d + 1/2) / (n + 1),
                      made non-decreasing by weighted isotonic regression; knots joined linearly in logit
                      space with a minimum slope (keeps rank ordering inside pooled bins, avoids piling
                      obligors on one PD); outside the first / last knot a slope of 1 is used; finally
                      shifted to the long-run average.
    The result is strictly increasing, so rank ordering (AUC) of the continuous PD is preserved."""
    pd_ = np.asarray(pd_, dtype=float)
    y = np.asarray(y, dtype=float)
    if method == "none":
        return {"method": "none"}
    z = _logit(pd_)
    if method == "logit_linear":
        cs = calibration_slope(y, pd_)
        a, b = float(cs["intercept"]), float(max(cs["slope"], 1e-3))
        c = _shift_to_mean(a + b * z, target_mean)
        return {
            "method": "logit_linear",
            "intercept": a + c,
            "slope": b,
            "target_mean": float(target_mean),
            "floor": float(floor),
        }
    if method == "isotonic_binned":
        order = np.argsort(z, kind="mergesort")
        bins = np.array_split(order, max(2, int(n_bins)))
        x = np.array([z[b].mean() for b in bins])
        n = np.array([len(b) for b in bins], dtype=float)
        d = np.array([y[b].sum() for b in bins], dtype=float)
        iso = isotonic_increasing(jeffreys_posterior_mean(d, n), n)
        yk = _logit(iso)
        for i in range(1, len(yk)):
            yk[i] = max(yk[i], yk[i - 1] + min_slope * (x[i] - x[i - 1]))
        rec = {
            "method": "isotonic_binned",
            "x_logit": x.tolist(),
            "y_logit": yk.tolist(),
            "n_bins": int(len(x)),
            "min_slope": float(min_slope),
            "shift": 0.0,
            "target_mean": float(target_mean),
            "floor": float(floor),
        }
        rec["shift"] = _shift_to_mean(_recal_logit(z, rec), target_mean)
        return rec
    raise ValueError(f"unknown recalibration {method}")


def _recal_logit(z: np.ndarray, rec: dict) -> np.ndarray:
    x, yk = np.asarray(rec["x_logit"]), np.asarray(rec["y_logit"])
    out = np.interp(z, x, yk)
    out = np.where(z < x[0], yk[0] + (z - x[0]), out)
    out = np.where(z > x[-1], yk[-1] + (z - x[-1]), out)
    return out


def apply_recalibration(pd_: np.ndarray, rec: dict | None) -> np.ndarray:
    """Recalibrated PD (floored, capped at 99.9%). rec None or method 'none' returns the input unchanged."""
    pd_ = np.asarray(pd_, dtype=float)
    if not rec or rec.get("method", "none") == "none":
        return pd_
    z = _logit(pd_)
    if rec["method"] == "logit_linear":
        out = _expit(rec["intercept"] + rec["slope"] * z)
    elif rec["method"] == "isotonic_binned":
        out = _expit(_recal_logit(z, rec) + rec["shift"])
    else:
        raise ValueError(f"unknown recalibration {rec['method']}")
    return np.clip(out, rec.get("floor", 0.0), 0.999)


def band_coherence(grade_pd, edges, rows, min_rows: int = 1) -> list:
    """Grades (1-based) whose PD lies outside its own band [lower, upper), among grades with at least
    min_rows rows."""
    lo = np.r_[0.0, np.asarray(edges, dtype=float)]
    hi = np.r_[np.asarray(edges, dtype=float), 1.0]
    g = np.asarray(grade_pd, dtype=float)
    r = np.asarray(rows)
    bad = ((g < lo - 1e-15) | (g >= hi)) & (r >= min_rows)
    return [int(i + 1) for i in np.flatnonzero(bad)]


# ------------------------------------------------------------------ migration
def migration_matrix(
    frame: pd.DataFrame, n_grades: int, id_col="obligor_id", year_col="fiscal_year", grade_col="grade"
):
    """One-year transitions between consecutive fiscal years of the same obligor.
    Returns (counts DataFrame n x n, statistics dict)."""
    f = frame[[id_col, year_col, grade_col]].sort_values([id_col, year_col], kind="mergesort")
    nxt = f.groupby(id_col, sort=False).shift(-1)
    m = (nxt[year_col] == f[year_col] + 1).to_numpy()
    a = f[grade_col].to_numpy()[m].astype(int)
    b = nxt[grade_col].to_numpy()[m].astype(int)
    cnt = np.zeros((n_grades, n_grades), dtype=int)
    np.add.at(cnt, (a - 1, b - 1), 1)
    labels = [f"G{i}" for i in range(1, n_grades + 1)]
    df = pd.DataFrame(cnt, index=labels, columns=labels)
    n = max(1, int(cnt.sum()))
    diff = b - a
    stats = {
        "pairs": int(cnt.sum()),
        "share_same": float((diff == 0).sum() / n),
        "share_within_1": float((np.abs(diff) <= 1).sum() / n),
        "share_up_risk": float((diff > 0).sum() / n),
        "share_down_risk": float((diff < 0).sum() / n),
        "share_move_gt_2": float((np.abs(diff) > 2).sum() / n),
        "mean_abs_notches": float(np.abs(diff).mean()) if len(diff) else float("nan"),
    }
    return df, stats


def irb_capital(pd_reg: np.ndarray, lgd: float, exposure: float, maturity: float = 2.5) -> np.ndarray:
    """Capital = 8% x RWA (risk-weighted assets) with the Basel CRE31 corporate risk weight."""
    return 0.08 * bp1.irb_corporate_risk_weight(pd_reg, lgd=lgd, maturity=maturity) * exposure
