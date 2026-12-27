"""BP4 Corporate Early Warning System - shared library.

Used by the BP4 notebooks, the tests and the alert service, so the early-warning signals, the alert tiers and
the lift / capture statistics are computed the same way everywhere. Uses only the project dataset (Lombardo et
al. 2022) and the BP1 / BP2 outputs built on it.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ccr_model import bp1

POLICY_REL = Path("BP4_Corporate_Early_Warning_System") / "config" / "bp4_policy.json"
MODEL_REL = Path("BP4_Corporate_Early_Warning_System") / "models" / "ews_model.json"
TIERS = ("Red", "Amber", "Watch")

# change ("delta") signals built from the Gold year-on-year columns; name -> (expression, bad direction)
#   bad direction +1: a higher value is worse; -1: a lower value is worse
RATIO_DELTAS = {
    "d_roa": ("roa - roa_lag1", -1),
    "d_tl_to_ta": ("tl_to_ta - tl_to_ta_lag1", +1),
    "d_wc_to_ta": ("wc_to_ta - wc_to_ta_lag1", -1),
    "d_re_to_ta": ("re_to_ta - re_to_ta_lag1", -1),
    "d_ebit_to_ta": ("ebit_to_ta - ebit_to_ta_lag1", -1),
    "d_current_ratio": ("current_ratio - current_ratio_lag1", -1),
    "d_net_margin": ("net_margin - net_margin_lag1", -1),
    "mv_growth": ("mv_growth", -1),
    "sales_growth": ("sales_growth", -1),
    "asset_growth": ("asset_growth", -1),
}
# drift from the company's own recent history: value now minus the mean of the two previous years
OWN_DRIFT = {
    "drift_roa": ("roa", ("roa_lag1", "roa_lag2"), -1),
    "drift_tl_to_ta": ("tl_to_ta", ("tl_to_ta_lag1", "tl_to_ta_lag2"), +1),
    "drift_mv_to_tl": ("mv_to_tl", ("mv_to_tl_lag1", "mv_to_tl_lag2"), -1),
}
MIGRATION = ("pd_level", "pd_log_ratio", "pd_change_pp", "notches_down")
STATE_FLAGS = ("liabilities_exceed_assets", "negative_ebitda")


# ------------------------------------------------------------------ policy
def load_policy(project_root: Path, expected_sha256: str | None = None) -> dict:
    p = Path(project_root) / POLICY_REL
    policy = json.loads(p.read_text(encoding="utf-8"))
    actual = bp1.criteria_hash(policy["criteria"])
    if actual != policy["criteria_sha256"]:
        raise RuntimeError(
            "bp4_policy.json criteria do not match their stored SHA-256 - edited after freezing. "
            "Re-run BP4_01."
        )
    if expected_sha256 and not actual.startswith(expected_sha256):
        raise RuntimeError(f"BP4 policy SHA-256 {actual[:16]} is not the expected {expected_sha256[:16]}.")
    return policy


# ------------------------------------------------------------------ signals
def feature_names() -> list:
    return [*MIGRATION, *RATIO_DELTAS, *OWN_DRIFT, *STATE_FLAGS]


def add_prior_year(
    frame: pd.DataFrame, cols: list, key: str = "obligor_id", year: str = "fiscal_year"
) -> pd.DataFrame:
    """Join each obligor's previous-year value of `cols` (exactly year - 1; otherwise missing)."""
    prev = frame[[key, year, *cols]].copy()
    prev[year] = prev[year] + 1
    prev = prev.rename(columns={c: f"{c}_prev" for c in cols})
    return frame.merge(prev, on=[key, year], how="left", validate="one_to_one")


def build_signals(frame: pd.DataFrame) -> pd.DataFrame:
    """Early-warning signals for each obligor-year. `frame` needs: pd (BP1 best-estimate PD), pd_prev, grade,
    grade_prev and the Gold ratio / lag columns. Missing prior data stays missing (no imputation here)."""
    out = pd.DataFrame(index=frame.index)
    p = frame["pd"].clip(1e-6, 1 - 1e-6)
    pp = frame["pd_prev"].clip(1e-6, 1 - 1e-6)
    out["pd_level"] = p
    out["pd_log_ratio"] = np.log(p / pp)
    out["pd_change_pp"] = 100 * (p - pp)
    out["notches_down"] = (frame["grade"] - frame["grade_prev"]).astype(float)
    for name, (expr, _) in RATIO_DELTAS.items():
        if " - " in expr:
            a, b = expr.split(" - ")
            out[name] = frame[a] - frame[b]
        else:
            out[name] = frame[expr]
    for name, (now, lags, _) in OWN_DRIFT.items():
        out[name] = frame[now] - frame[list(lags)].mean(axis=1, skipna=False)
    for f in STATE_FLAGS:
        out[f] = frame[f].astype(float)
    return out.replace([np.inf, -np.inf], np.nan)


def bad_direction(name: str) -> int:
    if name in RATIO_DELTAS:
        return RATIO_DELTAS[name][1]
    if name in OWN_DRIFT:
        return OWN_DRIFT[name][2]
    return +1  # migration signals and state flags: higher is worse


# ------------------------------------------------------------------ alert statistics
def capture(alert: np.ndarray, y: np.ndarray) -> float:
    """Share of the events (y = 1) that were alerted."""
    a, y = np.asarray(alert, bool), np.asarray(y, int)
    return float(a[y == 1].mean()) if y.sum() else float("nan")


def lift(alert: np.ndarray, y: np.ndarray) -> float:
    """Event rate among alerted / event rate among not alerted."""
    a, y = np.asarray(alert, bool), np.asarray(y, float)
    if a.sum() == 0 or (~a).sum() == 0:
        return float("nan")
    r1, r0 = y[a].mean(), y[~a].mean()
    return float(r1 / r0) if r0 > 0 else float("inf")


def lift_ci(alert, y, cluster, n_boot: int = 2000, seed: int = 42, level: float = 0.95) -> dict:
    """Lift with an obligor-clustered bootstrap interval (whole companies are resampled, because one company's
    yearly rows are not independent). Vectorised: one multinomial draw per replicate over the clusters."""
    a = np.asarray(alert, bool)
    y = np.asarray(y, float)
    codes, uniq = pd.factorize(pd.Series(cluster).astype(str))
    k = len(uniq)
    if k == 0:  # nothing to test (e.g. an empty segment)
        nan = float("nan")
        return {"lift": nan, "lo": nan, "hi": nan, "n_boot_valid": 0, "clusters": 0}
    # per-cluster sums: alerted rows, alerted events, not-alerted rows, not-alerted events
    s = np.zeros((k, 4))
    np.add.at(s[:, 0], codes, a)
    np.add.at(s[:, 1], codes, a * y)
    np.add.at(s[:, 2], codes, ~a)
    np.add.at(s[:, 3], codes, (~a) * y)
    rng = np.random.default_rng(seed)
    w = rng.multinomial(k, np.full(k, 1.0 / k), size=n_boot).astype(float)
    t = w @ s
    with np.errstate(divide="ignore", invalid="ignore"):
        r = (t[:, 1] / t[:, 0]) / (t[:, 3] / t[:, 2])
    r = r[np.isfinite(r)]
    q = (1 - level) / 2
    point = lift(a, y)
    lo, hi = (
        (float(np.quantile(r, q)), float(np.quantile(r, 1 - q))) if len(r) else (float("nan"), float("nan"))
    )
    return {"lift": point, "lo": lo, "hi": hi, "n_boot_valid": int(len(r)), "clusters": int(k)}


def tier_cutoffs(score: np.ndarray, shares: dict) -> dict:
    """Score cut-offs so that the top shares of `score` fall in Red, then Amber, then Watch (cumulative)."""
    s = np.asarray(score, float)
    cum, out = 0.0, {}
    for t in TIERS:
        cum += float(shares[t])
        out[t] = float(np.quantile(s, 1 - cum))
    return out


def assign_tier(score: np.ndarray, cutoffs: dict) -> np.ndarray:
    """'Red' / 'Amber' / 'Watch' / 'None' for each score (higher score = more risk)."""
    s = np.asarray(score, float)
    out = np.full(len(s), "None", dtype=object)
    for t in reversed(TIERS):  # Watch first, then overwrite with Amber and Red
        out[s >= cutoffs[t]] = t
    return out


# ------------------------------------------------------------------ candidate alert models
CANDIDATE_NAMES = ("trigger_count", "logistic", "lightgbm")
LGBM_PARAMS = {
    "n_estimators": 300,
    "learning_rate": 0.03,
    "num_leaves": 15,
    "min_child_samples": 50,
    "subsample": 0.8,
    "subsample_freq": 1,
    "colsample_bytree": 0.8,
    "reg_lambda": 1.0,
    "deterministic": True,
    "force_row_wise": True,
    "verbose": -1,
}


def _sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.asarray(z, dtype=float)))


def fit_candidate(name: str, X: pd.DataFrame, y: np.ndarray, seed: int = 42, threads: int = 1) -> dict:
    """Fit one candidate on a training frame of signals (columns = feature_names()).
    Returns a JSON-able model."""
    feats = list(X.columns)
    y = np.asarray(y, int)
    if name == "trigger_count":
        cut = {}
        for f in feats:
            v = X[f].to_numpy(float)
            v = v[np.isfinite(v)]
            if not len(v):
                cut[f] = None
                continue
            d = bad_direction(f)
            # worst 10%: top decile if higher is worse, bottom decile if lower is worse;
            # binary flags fire at 1
            if set(np.unique(v)) <= {0.0, 1.0}:
                cut[f] = 1.0
            else:
                cut[f] = float(np.quantile(v, 0.9 if d > 0 else 0.1))
        pdq = np.quantile(X["pd_level"].to_numpy(float), np.linspace(0, 1, 201)).tolist()
        return {
            "type": name,
            "features": feats,
            "cut": cut,
            "direction": {f: bad_direction(f) for f in feats},
            "pd_quantiles": pdq,
        }
    if name == "logistic":
        from sklearn.linear_model import LogisticRegression

        med = {f: float(np.nanmedian(X[f])) if X[f].notna().any() else 0.0 for f in feats}
        flags = [f for f in feats if X[f].isna().any()]
        Z = _logistic_design(X, med, flags)
        mu, sd = Z.mean(0), Z.std(0)
        sd[sd == 0] = 1.0
        lr = LogisticRegression(C=0.5, max_iter=5000, random_state=seed)
        lr.fit((Z - mu) / sd, y)
        return {
            "type": name,
            "features": feats,
            "median": med,
            "missing_flags": flags,
            "mean": mu.tolist(),
            "std": sd.tolist(),
            "coef": lr.coef_[0].tolist(),
            "intercept": float(lr.intercept_[0]),
        }
    if name == "lightgbm":
        import lightgbm as lgb

        mono = [bad_direction(f) for f in feats]
        clf = lgb.LGBMClassifier(**LGBM_PARAMS, random_state=seed, n_jobs=threads, monotone_constraints=mono)
        clf.fit(X.to_numpy(float), y)
        return {
            "type": name,
            "features": feats,
            "monotone": mono,
            "params": LGBM_PARAMS,
            "seed": seed,
            "booster": clf.booster_.model_to_string(),
        }
    raise ValueError(f"unknown candidate {name}")


def _logistic_design(X: pd.DataFrame, med: dict, flags: list) -> np.ndarray:
    base = np.column_stack([X[f].fillna(med[f]).to_numpy(float) for f in med])
    miss = np.column_stack([X[f].isna().to_numpy(float) for f in flags]) if flags else np.empty((len(X), 0))
    return np.hstack([base, miss])


_BOOSTERS: dict = {}


def _booster(model: dict):
    import lightgbm as lgb

    key = hash(model["booster"])
    if key not in _BOOSTERS:
        _BOOSTERS[key] = lgb.Booster(model_str=model["booster"])
    return _BOOSTERS[key]


def score_candidate(model: dict, X: pd.DataFrame) -> np.ndarray:
    """Early-warning score (higher = more urgent) for each row of a signal frame."""
    X = X[model["features"]]
    t = model["type"]
    if t == "trigger_count":
        n = np.zeros(len(X))
        for f, c in model["cut"].items():
            if c is None:
                continue
            v = X[f].to_numpy(float)
            d = model["direction"][f]
            with np.errstate(invalid="ignore"):
                hit = (v >= c) if d > 0 else (v <= c)
            n += np.where(np.isfinite(v), hit, False)
        q = np.asarray(model["pd_quantiles"])
        tie = np.interp(X["pd_level"].to_numpy(float), q, np.linspace(0, 1, len(q)))
        return n + 0.999 * tie
    if t == "logistic":
        Z = _logistic_design(X, model["median"], model["missing_flags"])
        Z = (Z - np.asarray(model["mean"])) / np.asarray(model["std"])
        return _sigmoid(Z @ np.asarray(model["coef"]) + model["intercept"])
    if t == "lightgbm":
        return _booster(model).predict(X.to_numpy(float))
    raise ValueError(f"unknown candidate type {t}")


def contributions(model: dict, X: pd.DataFrame) -> pd.DataFrame:
    """Per-row contribution of each signal to the score (positive = pushes towards an alert)."""
    X = X[model["features"]]
    t = model["type"]
    if t == "trigger_count":
        out = {}
        for f, c in model["cut"].items():
            v = X[f].to_numpy(float)
            d = model["direction"][f]
            with np.errstate(invalid="ignore"):
                hit = ((v >= c) if d > 0 else (v <= c)) if c is not None else np.zeros(len(v), bool)
            out[f] = np.where(np.isfinite(v), hit, False).astype(float)
        return pd.DataFrame(out, index=X.index)
    if t == "logistic":
        Z = _logistic_design(X, model["median"], model["missing_flags"])
        Z = (Z - np.asarray(model["mean"])) / np.asarray(model["std"])
        c = Z * np.asarray(model["coef"])
        k = len(model["features"])
        out = pd.DataFrame(c[:, :k], columns=model["features"], index=X.index)
        for j, f in enumerate(model["missing_flags"]):
            out[f] += c[:, k + j]
        return out
    if t == "lightgbm":
        c = _booster(model).predict(X.to_numpy(float), pred_contrib=True)
        return pd.DataFrame(c[:, :-1], columns=model["features"], index=X.index)
    raise ValueError(f"unknown candidate type {t}")


def reason_codes(model: dict, X: pd.DataFrame, k: int = 3) -> list:
    """Top-k signals pushing each row towards an alert, as 'signal1; signal2; signal3'."""
    c = contributions(model, X).to_numpy()
    names = np.asarray(model["features"])
    order = np.argsort(-c, axis=1)[:, :k]
    out = []
    for i, row in enumerate(order):
        out.append("; ".join(names[j] for j in row if c[i, j] > 0))
    return out


def model_sha256(model: dict) -> str:
    import hashlib

    m = {k: v for k, v in model.items() if k != "model_sha256"}
    return hashlib.sha256(
        json.dumps(m, sort_keys=True, separators=(",", ":"), default=float).encode("utf-8")
    ).hexdigest()


def load_model(project_root: Path) -> dict:
    p = Path(project_root) / MODEL_REL
    m = json.loads(p.read_text(encoding="utf-8"))
    if model_sha256(m) != m.get("model_sha256"):
        raise RuntimeError(
            "ews_model.json does not match its stored SHA-256 - edited after BP4_02. Re-run BP4_02."
        )
    return m


def psi(expected: np.ndarray, actual: np.ndarray, bins: int = 10) -> float:
    """Population stability index with decile bins of the expected (development) scores."""
    e = np.asarray(expected, float)
    a = np.asarray(actual, float)
    edges = np.unique(np.quantile(e, np.linspace(0, 1, bins + 1)))
    edges[0], edges[-1] = -np.inf, np.inf
    pe = np.histogram(e, edges)[0] / len(e) + 1e-6
    pa = np.histogram(a, edges)[0] / len(a) + 1e-6
    return float(np.sum((pa - pe) * np.log(pa / pe)))


def tier_default_rates(tier: np.ndarray, y: np.ndarray) -> dict:
    t = np.asarray(tier)
    y = np.asarray(y, float)
    return {k: (float(y[t == k].mean()) if (t == k).any() else float("nan")) for k in (*TIERS, "None")}


def strictly_ordered(rates: dict) -> bool:
    v = [rates[k] for k in (*TIERS, "None")]
    return all(np.isfinite(v)) and all(a > b for a, b in zip(v, v[1:]))


def raw_columns() -> list:
    """Gold ratio and flag columns the signals are built from (besides pd, pd_prev, grade, grade_prev)."""
    cols = set(STATE_FLAGS)
    for expr, _ in RATIO_DELTAS.values():
        cols.update(expr.split(" - "))
    for now, lags, _ in OWN_DRIFT.values():
        cols.update((now, *lags))
    return sorted(cols)


def content_fingerprint(model: dict) -> str:
    """SHA-256 of what decides the scores: the model content without build metadata (build time, file hashes)
    and without the LightGBM '[num_threads: n]' line, which records the thread count of the build machine but
    does not change any prediction. Two builds with the same fingerprint score every row identically."""
    import hashlib

    m = {k: v for k, v in model.items() if k not in ("created_utc", "model_sha256", "content_sha256")}
    if isinstance(m.get("booster"), str):
        m["booster"] = "\n".join(ln for ln in m["booster"].split("\n") if not ln.startswith("[num_threads:"))
    blob = json.dumps(m, sort_keys=True, separators=(",", ":"), default=float).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()
