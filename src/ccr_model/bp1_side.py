"""BP1 model training helpers that run in a SEPARATE PROCESS (spawn) as well as in the notebook process.

Why a separate process: XGBoost, CatBoost and EBM are trained while LightGBM is tuned in the notebook, and the
cross-validation folds run in worker processes. Keeping each worker in its own process isolates native
libraries (a crash in one cannot kill the Jupyter kernel) and lets the folds use the cores in parallel.
Every function is deterministic for a given seed and thread count.
"""

from __future__ import annotations

import os
import time

import numpy as np

MODEL_ORDER = [
    "Logistic regression",
    "EBM (monotone)",
    "LightGBM (monotone)",
    "XGBoost (monotone)",
    "CatBoost (monotone)",
    "Ensemble (top 3)",
]  # interpretability preference, most interpretable first

XGB_PARAMS = {
    "objective": "binary:logistic",
    "eval_metric": "auc",
    "tree_method": "hist",
    "max_depth": 4,
    "eta": 0.03,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "min_child_weight": 5,
    "lambda": 1.0,
}
CAT_PARAMS = {
    "learning_rate": 0.05,
    "depth": 5,
    "loss_function": "Logloss",
    "eval_metric": "AUC",
    "boosting_type": "Plain",
    "allow_writing_files": False,
    "verbose": False,
}
EBM_PARAMS = {"interactions": 10, "outer_bags": 8}


def _threads(n: int) -> None:
    import warnings

    warnings.filterwarnings(
        "ignore", message="Missing values detected"
    )  # EBM display notice; missing values are scored
    for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[k] = str(n)


def _xgb_params(mc, nthreads, seed):
    p = dict(XGB_PARAMS)
    p.update(
        {"seed": seed, "nthread": nthreads, "monotone_constraints": "(" + ",".join(str(m) for m in mc) + ")"}
    )
    return p


def train_side(
    x_tr: np.ndarray,
    y_tr: np.ndarray,
    x_va: np.ndarray,
    y_va: np.ndarray,
    feats: list,
    mc: list,
    nthreads: int,
    seed: int = 42,
) -> dict:
    """Screening run: XGBoost, CatBoost and EBM with early stopping on the validation fold.
    Returns {name: (model, raw validation scores, seconds, note)}."""
    _threads(nthreads)
    import xgboost as xgb
    from catboost import CatBoostClassifier, Pool
    from interpret.glassbox import ExplainableBoostingClassifier

    out = {}
    t = time.perf_counter()
    dtr = xgb.DMatrix(x_tr, label=y_tr, feature_names=feats)
    dva = xgb.DMatrix(x_va, label=y_va, feature_names=feats)
    m = xgb.train(
        _xgb_params(mc, nthreads, seed),
        dtr,
        num_boost_round=3000,
        evals=[(dva, "valid")],
        early_stopping_rounds=100,
        verbose_eval=False,
    )
    out["XGBoost (monotone)"] = (
        m,
        m.predict(dva, iteration_range=(0, m.best_iteration + 1)),
        time.perf_counter() - t,
        f"{m.best_iteration + 1} trees",
    )
    t = time.perf_counter()
    m = CatBoostClassifier(
        iterations=3000,
        random_seed=seed,
        thread_count=nthreads,
        od_type="Iter",
        od_wait=100,
        use_best_model=True,
        monotone_constraints=mc,
        **CAT_PARAMS,
    )
    m.fit(Pool(x_tr, y_tr, feature_names=feats), eval_set=Pool(x_va, y_va, feature_names=feats))
    out["CatBoost (monotone)"] = (
        m,
        m.predict_proba(x_va)[:, 1],
        time.perf_counter() - t,
        f"{m.get_best_iteration() + 1} trees",
    )
    t = time.perf_counter()
    m = ExplainableBoostingClassifier(
        feature_names=feats, monotone_constraints=mc, n_jobs=nthreads, random_state=seed, **EBM_PARAMS
    )
    m.fit(x_tr, y_tr)
    out["EBM (monotone)"] = (
        m,
        m.predict_proba(x_va)[:, 1],
        time.perf_counter() - t,
        "10 pairwise interactions, 8 outer bags",
    )
    return out


def fit_fixed(
    name: str,
    spec: dict,
    x_tr: np.ndarray,
    y_tr: np.ndarray,
    feats: list,
    mc: list,
    nthreads: int,
    seed: int = 42,
):
    """Fit one model with a FIXED specification (no early stopping, no look at validation labels).
    Used for every cross-validation fold and for the final refit, so all fits are like-for-like."""
    _threads(nthreads)
    if name == "LightGBM (monotone)":
        import lightgbm as lgb

        p = dict(spec["params"])
        p.update({"num_threads": nthreads, "monotone_constraints": mc, "seed": seed, "deterministic": True})
        return lgb.train(
            p,
            lgb.Dataset(x_tr, y_tr, feature_name=feats, params={"max_bin": 255, "verbosity": -1}),
            num_boost_round=int(spec["rounds"]),
        )
    if name == "XGBoost (monotone)":
        import xgboost as xgb

        return xgb.train(
            _xgb_params(mc, nthreads, seed),
            xgb.DMatrix(x_tr, label=y_tr, feature_names=feats),
            num_boost_round=int(spec["rounds"]),
        )
    if name == "CatBoost (monotone)":
        from catboost import CatBoostClassifier, Pool

        m = CatBoostClassifier(
            iterations=int(spec["rounds"]),
            random_seed=seed,
            thread_count=nthreads,
            monotone_constraints=mc,
            **CAT_PARAMS,
        )
        return m.fit(Pool(x_tr, y_tr, feature_names=feats))
    if name == "EBM (monotone)":
        from interpret.glassbox import ExplainableBoostingClassifier

        m = ExplainableBoostingClassifier(
            feature_names=feats, monotone_constraints=mc, n_jobs=nthreads, random_state=seed, **EBM_PARAMS
        )
        return m.fit(x_tr, y_tr)
    if name == "Logistic regression":
        import pandas as pd
        from sklearn.linear_model import LogisticRegression

        from ccr_model import bp1

        df = pd.DataFrame(x_tr, columns=feats)
        prep = bp1.fit_preprocessor(df, feats)
        m = LogisticRegression(C=float(spec["C"]), solver="lbfgs", max_iter=2000).fit(
            bp1.transform(df, prep), y_tr
        )
        return {"model": m, "prep": prep}
    raise ValueError(f"unknown model {name}")


def predict_raw(name: str, model, x: np.ndarray, feats: list) -> np.ndarray:
    """Raw default probability from a model fitted by fit_fixed."""
    if name == "LightGBM (monotone)":
        return np.asarray(model.predict(x), dtype=np.float64)
    if name == "XGBoost (monotone)":
        import xgboost as xgb

        return np.asarray(model.predict(xgb.DMatrix(x, feature_names=feats)), dtype=np.float64)
    if name == "Logistic regression":
        import pandas as pd

        from ccr_model import bp1

        return model["model"].predict_proba(bp1.transform(pd.DataFrame(x, columns=feats), model["prep"]))[
            :, 1
        ]
    return np.asarray(model.predict_proba(x)[:, 1], dtype=np.float64)


def cv_fold_job(
    name: str,
    spec: dict,
    x_tr: np.ndarray,
    y_tr: np.ndarray,
    x_va: np.ndarray,
    feats: list,
    mc: list,
    nthreads: int,
    seed: int = 42,
) -> tuple[np.ndarray, float]:
    """One cross-validation job: fixed-spec fit on the fold's training years, raw validation scores."""
    t = time.perf_counter()
    m = fit_fixed(name, spec, x_tr, y_tr, feats, mc, nthreads, seed)
    return predict_raw(name, m, x_va, feats), time.perf_counter() - t


def refit_job(
    name: str, spec: dict, x: np.ndarray, y: np.ndarray, feats: list, mc: list, nthreads: int, seed: int = 42
):
    """Final refit on the whole development window; returns the fitted model (picklable)."""
    return fit_fixed(name, spec, x, y, feats, mc, nthreads, seed)


def load_champion(models_dir) -> tuple:
    """Load champion.json and its member model files (joblib)."""
    import json
    from pathlib import Path

    import joblib

    md = Path(models_dir)
    champ = json.loads((md / "champion.json").read_text(encoding="utf-8"))
    models = {m: joblib.load(md / f) for m, f in champ["member_files"].items()}
    return champ, models


def score_raw(champ: dict, models: dict, x: np.ndarray) -> np.ndarray:
    """Raw champion score: single model, or the mean of member logits for the ensemble."""
    from ccr_model import bp1

    feats = champ["features"]
    r = [predict_raw(m, models[m], x, feats) for m in champ["members"]]
    return r[0] if len(r) == 1 else bp1.combine_logits(r)


def score_pd(champ: dict, models: dict, x: np.ndarray, regulatory: bool = False) -> np.ndarray:
    """Calibrated PD: best estimate (default) or regulatory PD with the Margin of Conservatism."""
    from ccr_model import bp1

    cal = champ["calibration_regulatory"] if regulatory else champ["calibration"]
    return bp1.apply_calibration(score_raw(champ, models, x), cal)


def member_contributions(name: str, model, x: np.ndarray, feats: list) -> np.ndarray:
    """Per-feature log-odds contributions (SHAP-type) of one member model; EBM pair terms split equally."""
    if name == "LightGBM (monotone)":
        return np.asarray(model.predict(x, pred_contrib=True))[:, :-1]
    if name == "XGBoost (monotone)":
        import xgboost as xgb

        return np.asarray(model.predict(xgb.DMatrix(x, feature_names=feats), pred_contribs=True))[:, :-1]
    if name == "CatBoost (monotone)":
        from catboost import Pool

        return np.asarray(model.get_feature_importance(Pool(x, feature_names=feats), type="ShapValues"))[
            :, :-1
        ]
    if name == "Logistic regression":
        import pandas as pd

        from ccr_model import bp1

        return bp1.transform(pd.DataFrame(x, columns=feats), model["prep"]) * model["model"].coef_[0]
    terms = model.eval_terms(x)
    out = np.zeros((len(x), len(feats)))
    for t_i, feats_t in enumerate(model.term_features_):
        for fi in feats_t:
            out[:, fi] += terms[:, t_i] / len(feats_t)
    return out


def contributions(champ: dict, models: dict, x: np.ndarray) -> np.ndarray:
    """Champion contributions: the ensemble uses the mean of member log-odds contributions."""
    feats = champ["features"]
    return np.mean([member_contributions(m, models[m], x, feats) for m in champ["members"]], axis=0)


def reason_codes(contrib: np.ndarray, feats: list, top: int = 4) -> list:
    """Top drivers that INCREASE risk for each row (largest positive contributions), as adverse-action style
    reason codes. Rows with fewer risk-increasing drivers get fewer codes."""
    out = []
    order = np.argsort(-contrib, axis=1)[:, :top]
    for i, row in enumerate(order):
        out.append([feats[j] for j in row if contrib[i, j] > 0])
    return out
