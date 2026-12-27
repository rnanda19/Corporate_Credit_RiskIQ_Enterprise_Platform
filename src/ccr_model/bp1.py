"""BP1 Corporate PD Scoring - shared library.

One implementation used by BP1_02 (modelling), BP1_03 (validation) and the scoring service, so the
population, features, preprocessing and PD calibration are identical everywhere.
Everything is deterministic; nothing is fabricated.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

POLICY_REL = Path("BP1_Corporate_PD_Scoring") / "config" / "bp1_policy.json"
DIRECTION = {"higher = riskier": 1, "lower = riskier": -1}


# ------------------------------------------------------------------ policy
def criteria_hash(criteria: dict) -> str:
    """SHA-256 of the canonical criteria JSON (same canonical form as BP1_01)."""
    canon = json.dumps(criteria, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def load_policy(project_root: Path, expected_sha256: str | None = None) -> dict:
    """Load the frozen BP1 policy and verify it has not been edited since it was frozen."""
    p = Path(project_root) / POLICY_REL
    policy = json.loads(p.read_text(encoding="utf-8"))
    actual = criteria_hash(policy["criteria"])
    if actual != policy["criteria_sha256"]:
        raise RuntimeError(
            "bp1_policy.json criteria do not match their stored SHA-256 - the file was edited after "
            "freezing. Re-run BP1_01 to restore it."
        )
    if expected_sha256 and not actual.startswith(expected_sha256):
        raise RuntimeError(f"Policy SHA-256 {actual[:16]} is not the expected {expected_sha256[:16]}.")
    return policy


def monotone_map(policy: dict) -> dict:
    """feature -> +1 (higher = riskier) / -1 (lower = riskier)."""
    return {f: DIRECTION[d] for f, d in policy["criteria"]["explainability"]["monotone_constraints"].items()}


# ------------------------------------------------------------------ population and features
def add_engineered(df: pd.DataFrame) -> pd.DataFrame:
    """BP1 engineered features - definitions frozen in the policy (criteria.engineered_features)."""
    out = df.copy()
    out["debt_to_ebitda_pos"] = out["debt_to_ebitda"].where(out["ebitda"] > 0)
    return out


def apply_population(gold: pd.DataFrame, data_end_year: int, horizon: int = 1) -> pd.DataFrame:
    """Policy filters from BP1_01: no post-default rows, observable outcome, outcome-independent window,
    no critical data-quality failures."""
    t = f"target_{horizon}y"
    m = (
        (gold["post_default_row"] == 0)
        & (gold[f"{t}_observable"] == 1)
        & ((gold["fiscal_year"] + horizon) <= data_end_year)
        & (gold["dq_critical_fail"] == 0)
    )
    out = gold.loc[m].copy()
    out[t] = out[t].astype(np.int8)
    return out


def select_features(
    train: pd.DataFrame,
    candidates: list,
    target: str,
    must_keep: list,
    max_features: int = 30,
    corr_max: float = 0.90,
) -> pd.DataFrame:
    """Deterministic, train-only selection: keep every monotone-constraint feature, then add the strongest
    remaining features (univariate AUC) whose |Spearman correlation| with every kept feature is <= corr_max.
    """
    y = train[target].to_numpy()
    rows = []
    for f in candidates:
        x = train[f].to_numpy(dtype=float)
        m = ~np.isnan(x)
        a = auc(y[m], x[m]) if m.sum() > 100 and 0 < y[m].sum() < m.sum() else np.nan
        rows.append(
            {
                "feature": f,
                "train_auc": np.nan if np.isnan(a) else max(a, 1 - a),
                "coverage_pct": round(100 * m.mean(), 2),
            }
        )
    rank = (
        pd.DataFrame(rows)
        .sort_values(["train_auc", "feature"], ascending=[False, True])
        .reset_index(drop=True)
    )
    ranks = train[candidates].rank(pct=True)  # Spearman = Pearson on ranks
    kept = [f for f in rank.feature if f in must_keep]
    reason = {f: "monotone-constraint feature (always kept)" for f in kept}
    for f in rank.feature:
        if len(kept) >= max_features:
            break
        if f in kept or np.isnan(rank.set_index("feature").train_auc[f]):
            continue
        c = ranks[kept].corrwith(ranks[f]).abs()
        if (c > corr_max).any():
            reason[f] = f"dropped: |Spearman| {c.max():.2f} with {c.idxmax()}"
            continue
        kept.append(f)
        reason[f] = "added: strong and not redundant"
    rank["selected"] = rank.feature.isin(kept)
    rank["reason"] = rank.feature.map(reason).fillna("not reached (feature cap)")
    return rank


# ------------------------------------------------------------------ fast metrics (WARP)
def auc(y: np.ndarray, s: np.ndarray) -> float:
    """Rank-based AUC (Mann-Whitney), ties handled by midranks; identical to sklearn roc_auc_score."""
    y = np.asarray(y).astype(bool)
    s = np.asarray(s, dtype=float)
    n1 = int(y.sum())
    n0 = len(y) - n1
    if n1 == 0 or n0 == 0:
        return float("nan")
    order = np.argsort(s, kind="mergesort")
    ss = s[order]
    ranks = np.empty(len(s), dtype=float)
    # midranks for ties
    starts = np.r_[0, np.flatnonzero(np.diff(ss)) + 1]
    ends = np.r_[starts[1:], len(ss)]
    mid = (starts + ends + 1) / 2.0
    ranks[order] = np.repeat(mid, ends - starts)
    return float((ranks[y].sum() - n1 * (n1 + 1) / 2.0) / (n1 * n0))


def boot_auc_ci(
    y: np.ndarray, s: np.ndarray, reps: int = 500, seed: int = 42, level: float = 0.95
) -> tuple[float, float]:
    """Poisson-bootstrap confidence interval for AUC (each observation gets a Poisson(1) weight per resample).

    WARP: a sum of independent Poisson(1) weights over c observations is exactly Poisson(c), so every
    run of non-defaults between two consecutive default scores is drawn as ONE block weight. Each
    resample needs about 2 x (distinct default scores) draws instead of one per observation - same
    distribution, far less work.
    Ties between a default and non-defaults count one half, as in the Mann-Whitney AUC."""
    y = np.asarray(y).astype(bool)
    s = np.asarray(s, dtype=float)
    uniq, inv = np.unique(s, return_inverse=True)
    pos_g = np.bincount(inv, weights=y, minlength=len(uniq))
    neg_g = np.bincount(inv, weights=~y, minlength=len(uniq))
    gi = np.flatnonzero(pos_g > 0)  # score groups that contain defaults
    cneg = np.r_[0.0, np.cumsum(neg_g)]  # cneg[k] = non-defaults in groups < k
    prev_end = np.r_[0, gi[:-1] + 1]
    neg_before = cneg[gi] - cneg[prev_end]  # non-default-only block before each default group
    neg_after = cneg[-1] - cneg[gi[-1] + 1]  # trailing non-defaults (denominator only)
    rng = np.random.default_rng(seed)
    wb = rng.poisson(neg_before, size=(reps, len(gi))).astype(np.float64)
    wt = rng.poisson(neg_g[gi], size=(reps, len(gi))).astype(np.float64)  # non-defaults tied with defaults
    wp = rng.poisson(pos_g[gi], size=(reps, len(gi))).astype(np.float64)
    wa = rng.poisson(neg_after, size=reps).astype(np.float64)
    below = np.cumsum(wb, axis=1) + (np.cumsum(wt, axis=1) - wt)
    num = (wp * (below + 0.5 * wt)).sum(axis=1)
    den = wp.sum(axis=1) * (wb.sum(axis=1) + wt.sum(axis=1) + wa)
    a = num[den > 0] / den[den > 0]
    lo = (1 - level) / 2
    return float(np.quantile(a, lo)), float(np.quantile(a, 1 - lo))


def information_value(x: np.ndarray, y: np.ndarray, bins: int = 10) -> float:
    """Information value with quantile bins (pandas qcut semantics: right-closed, lowest edge included,
    duplicate edges dropped), a separate MISSING bin and +0.5 smoothing. Vectorised (WARP); identical to
    the pandas qcut/groupby version to machine precision."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    m = ~np.isnan(x)
    xv = x[m]
    u = np.unique(xv)
    if len(u) > bins:
        edges = np.unique(np.quantile(xv, np.linspace(0, 1, bins + 1)))
        b = np.clip(np.searchsorted(edges, xv, side="left") - 1, 0, len(edges) - 2)
    else:
        b = np.searchsorted(u, xv)
    nb = int(b.max()) + 1 if len(b) else 0
    cnt = np.bincount(b, minlength=nb).astype(float)
    bad = np.bincount(b, weights=y[m], minlength=nb)
    keep = cnt > 0
    cnt, bad = cnt[keep], bad[keep]
    if (~m).any():
        cnt = np.r_[cnt, float((~m).sum())]
        bad = np.r_[bad, float(y[~m].sum())]
    good = cnt - bad + 0.5
    bad = bad + 0.5
    pb, pg = bad / bad.sum(), good / good.sum()
    return float(((pb - pg) * np.log(pb / pg)).sum())


def weighted_auc_matrix(y: np.ndarray, s: np.ndarray, w: np.ndarray) -> np.ndarray:
    """AUC for each row of a weight matrix w (reps x n) with one sort of s; ties count one half."""
    y = np.asarray(y).astype(bool)
    s = np.asarray(s, dtype=float)
    uniq, inv = np.unique(s, return_inverse=True)
    order = np.argsort(inv, kind="mergesort")
    starts = np.r_[0, np.flatnonzero(np.diff(inv[order])) + 1]
    wo, yo = w[:, order], y[order]
    wp = np.add.reduceat(wo * yo, starts, axis=1)
    wn = np.add.reduceat(wo * ~yo, starts, axis=1)
    below = np.cumsum(wn, axis=1) - wn
    num = (wp * (below + 0.5 * wn)).sum(axis=1)
    den = wp.sum(axis=1) * wn.sum(axis=1)
    return np.where(den > 0, num / np.where(den > 0, den, 1.0), np.nan)


def boot_auc_diff_ci(
    y: np.ndarray,
    s_model: np.ndarray,
    s_bench: np.ndarray,
    reps: int = 1000,
    seed: int = 42,
    level: float = 0.95,
    chunk: int = 100,
) -> dict:
    """PAIRED Poisson bootstrap of AUC(model) - AUC(benchmark): both scores use the same resampling weights,
    so the interval reflects the uncertainty of the difference, not of each AUC separately."""
    rng = np.random.default_rng(seed)
    diffs = []
    for done in range(0, reps, chunk):
        r = min(chunk, reps - done)
        w = rng.poisson(1.0, size=(r, len(y))).astype(np.float64)
        diffs.append(weighted_auc_matrix(y, s_model, w) - weighted_auc_matrix(y, s_bench, w))
    d = np.concatenate(diffs)
    d = d[~np.isnan(d)]
    lo = (1 - level) / 2
    return {
        "diff": float(auc(y, s_model) - auc(y, s_bench)),
        "ci_low": float(np.quantile(d, lo)),
        "ci_high": float(np.quantile(d, 1 - lo)),
        "p_le_0": float((d <= 0).mean()),
        "reps": int(len(d)),
    }


def decile_significance(deciles: pd.DataFrame) -> pd.DataFrame:
    """Per decile: two-sided Poisson test of observed vs expected defaults; for each adjacent inversion, a
    one-sided Fisher exact test that the lower-PD decile really has the higher default rate."""
    from scipy.stats import fisher_exact, poisson

    d = deciles.copy()
    d["expected"] = d["mean_pd"] * d["rows"]
    pv = []
    for o, e in zip(d["defaults"], d["expected"]):
        lo, hi = poisson.cdf(o, e), poisson.sf(o - 1, e)
        pv.append(float(min(1.0, 2 * min(lo, hi))))
    d["p_value_obs_vs_exp"] = pv
    inv_p = [np.nan]
    for i in range(1, len(d)):
        a, na = int(d["defaults"].iloc[i - 1]), int(d["rows"].iloc[i - 1])
        b, nb = int(d["defaults"].iloc[i]), int(d["rows"].iloc[i])
        if a / na > b / nb:
            inv_p.append(float(fisher_exact([[a, na - a], [b, nb - b]], alternative="greater")[1]))
        else:
            inv_p.append(np.nan)
    d["inversion_p_value"] = inv_p
    return d


def ks(y: np.ndarray, s: np.ndarray) -> float:
    """Kolmogorov-Smirnov statistic between the score distributions of defaults and non-defaults."""
    y = np.asarray(y).astype(bool)
    s = np.asarray(s, dtype=float)
    order = np.argsort(-s, kind="mergesort")
    yo = y[order]
    tpr = np.cumsum(yo) / max(1, yo.sum())
    fpr = np.cumsum(~yo) / max(1, (~yo).sum())
    return float(np.max(tpr - fpr))


def psi(expected: np.ndarray, actual: np.ndarray, bins: int = 10) -> float:
    """Population Stability Index with decile edges fixed on `expected`."""
    e = np.asarray(expected, dtype=float)
    a = np.asarray(actual, dtype=float)
    edges = np.unique(np.quantile(e[~np.isnan(e)], np.linspace(0, 1, bins + 1)))
    edges[0], edges[-1] = -np.inf, np.inf
    pe = np.histogram(e, edges)[0] / len(e) + 1e-6
    pa = np.histogram(a, edges)[0] / len(a) + 1e-6
    return float(((pa - pe) * np.log(pa / pe)).sum())


# ------------------------------------------------------------------ logistic preprocessing
def fit_preprocessor(train: pd.DataFrame, features: list) -> dict:
    """Train-only: median imputation, 1st/99th percentile clipping, standardisation."""
    x = train[features].astype(float)
    lo, hi, med = x.quantile(0.01), x.quantile(0.99), x.median()
    xc = x.clip(lo, hi, axis=1).fillna(med)
    return {
        "features": features,
        "lo": lo.to_dict(),
        "hi": hi.to_dict(),
        "median": med.to_dict(),
        "mean": xc.mean().to_dict(),
        "std": xc.std(ddof=0).replace(0, 1.0).to_dict(),
    }


def transform(df: pd.DataFrame, prep: dict) -> np.ndarray:
    f = prep["features"]
    x = (
        df[f]
        .astype(float)
        .clip(pd.Series(prep["lo"]), pd.Series(prep["hi"]), axis=1)
        .fillna(pd.Series(prep["median"]))
    )
    return ((x - pd.Series(prep["mean"])) / pd.Series(prep["std"])).to_numpy(dtype=np.float64)


# ------------------------------------------------------------------ PD calibration
def _logit(p):
    p = np.clip(np.asarray(p, dtype=float), 1e-9, 1 - 1e-9)
    return np.log(p / (1 - p))


def _sigmoid(z):
    return 1.0 / (1.0 + np.exp(-z))


def fit_calibration(
    raw_cal: np.ndarray,
    y_cal: np.ndarray,
    raw_anchor: np.ndarray,
    target_mean: float,
    floor: float,
    groups: np.ndarray | None = None,
) -> dict:
    """Two-step PD calibration.

    1. Slope: Platt regression of the default flag on logit(raw score). With `groups` (e.g. the
       cross-validation fold of each out-of-fold score) every group gets its own intercept (period
       fixed effects), so differences in the base level of the fold models cannot flatten the slope;
       the slope then measures only how ranking maps to risk within a period.
    2. Intercept: shifted so the mean PD over the anchor sample equals the long-run average default
       rate (Basel central tendency), with the PD floor applied.
    """
    from sklearn.linear_model import LogisticRegression

    z = _logit(raw_cal).reshape(-1, 1)
    if groups is None:
        lr = LogisticRegression(C=1e6, solver="lbfgs", max_iter=1000).fit(z, y_cal)
        b = float(lr.coef_[0, 0])
        method = "platt_slope_plus_central_tendency_intercept"
    else:
        g = np.asarray(groups)
        levels = np.unique(g)
        dummies = (g.reshape(-1, 1) == levels.reshape(1, -1)).astype(float)
        lr = LogisticRegression(C=1e6, solver="lbfgs", max_iter=2000, fit_intercept=False)
        lr.fit(np.hstack([z, dummies]), y_cal)
        b = float(lr.coef_[0, 0])
        method = "platt_slope_with_period_fixed_effects_plus_central_tendency_intercept"
    intercept = central_tendency_intercept(raw_anchor, b, target_mean, floor)
    return {
        "method": method,
        "slope": b,
        "intercept": intercept,
        "floor": float(floor),
        "target_mean": float(target_mean),
    }


def central_tendency_intercept(
    raw_anchor: np.ndarray, slope: float, target_mean: float, floor: float
) -> float:
    """Intercept a such that mean(max(sigmoid(a + slope * logit(raw)), floor)) = target_mean."""
    za = slope * _logit(raw_anchor)
    lo, hi = -30.0, 30.0
    for _ in range(200):  # bisection on the intercept
        mid = (lo + hi) / 2
        if np.maximum(_sigmoid(mid + za), floor).mean() > target_mean:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def long_run_average(years: np.ndarray, rates: np.ndarray, window: tuple, moc_z: float = 1.2816) -> dict:
    """Long-run average (LRA) of yearly default rates over a representative window, plus a Margin of
    Conservatism (MoC) for estimation error: moc_z x standard error of that mean (1.2816 = one-sided 90%)."""
    y = np.asarray(years)
    r = np.asarray(rates, dtype=float)
    m = (y >= window[0]) & (y <= window[1])
    v = r[m]
    lra = float(v.mean())
    se = float(v.std(ddof=1) / np.sqrt(len(v))) if len(v) > 1 else 0.0
    return {
        "window": [int(window[0]), int(window[1])],
        "years": int(m.sum()),
        "lra": lra,
        "se": se,
        "moc_z": float(moc_z),
        "moc": float(moc_z * se),
        "lra_with_moc": float(lra + moc_z * se),
    }


def combine_logits(raws: list) -> np.ndarray:
    """Ensemble score: probability from the mean of the members' logits (deployable - no batch ranks)."""
    z = np.mean([_logit(r) for r in raws], axis=0)
    return _sigmoid(z)


def apply_calibration(raw: np.ndarray, cal: dict) -> np.ndarray:
    return np.maximum(_sigmoid(cal["intercept"] + cal["slope"] * _logit(raw)), cal["floor"])


def decile_table(y: np.ndarray, pd_: np.ndarray, bins: int = 10) -> pd.DataFrame:
    """Deciles by PD (1 = lowest risk) with observed vs predicted default rates."""
    d = pd.DataFrame({"y": np.asarray(y), "pd": np.asarray(pd_)})
    d["decile"] = pd.qcut(d["pd"].rank(method="first"), bins, labels=list(range(1, bins + 1)))
    t = (
        d.groupby("decile", observed=True)
        .agg(rows=("y", "size"), defaults=("y", "sum"), mean_pd=("pd", "mean"))
        .reset_index()
    )
    t["observed_dr"] = t.defaults / t.rows
    return t


def inversions(observed_dr: pd.Series) -> int:
    """Number of adjacent deciles where the observed default rate falls as risk rises."""
    v = np.asarray(observed_dr, dtype=float)
    return int((np.diff(v) < 0).sum())


def defaults_interval(pd_: np.ndarray, z: float = 1.96) -> tuple[float, float, float]:
    """Expected defaults and 95% interval (normal approximation to the Poisson-binomial)."""
    p = np.asarray(pd_, dtype=float)
    mu, sd = p.sum(), np.sqrt((p * (1 - p)).sum())
    return float(mu), float(mu - z * sd), float(mu + z * sd)


def array_sha256(a: np.ndarray, decimals: int = 12) -> str:
    """Reproducibility fingerprint of a prediction vector."""
    return hashlib.sha256(np.round(np.asarray(a, dtype=np.float64), decimals).tobytes()).hexdigest()


def irb_corporate_risk_weight(pd_: np.ndarray, lgd: float = 0.40, maturity: float = 2.5) -> np.ndarray:
    """Basel IRB (internal ratings-based) risk weight for corporate exposures (CRE31 formula, no SME size
    adjustment, no output floor). Returns RWA per unit of EAD (exposure at default): 12.5 x K."""
    from scipy.stats import norm

    p = np.clip(np.asarray(pd_, dtype=float), 1e-12, 0.999999)
    w = (1 - np.exp(-50 * p)) / (1 - np.exp(-50))
    r = 0.12 * w + 0.24 * (1 - w)
    b = (0.11852 - 0.05478 * np.log(p)) ** 2
    k = lgd * norm.cdf((norm.ppf(p) + np.sqrt(r) * norm.ppf(0.999)) / np.sqrt(1 - r)) - p * lgd
    k = k * (1 + (maturity - 2.5) * b) / (1 - 1.5 * b)
    return 12.5 * np.maximum(k, 0.0)
