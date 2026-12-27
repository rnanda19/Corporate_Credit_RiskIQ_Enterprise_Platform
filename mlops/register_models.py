"""Register the six validated Corporate Credit Risk IQ models in an MLflow model registry.

Reads only saved results (the rollup feeds in 99_Executive_Rollup/artifacts and each model's files), so it
re-estimates nothing. For every business problem it records one MLflow run with the policy, data and content
fingerprints as parameters, the headline validation metrics, the governance verdict as tags and the model
files as artifacts, then creates a registry version with the alias "champion" (validated) or "conditional"
(accepted with conditions).

    pip install mlflow
    python mlops/register_models.py                              # local registry: mlops/mlflow.db
    mlflow ui --backend-store-uri sqlite:///mlops/mlflow.db      # browse at http://127.0.0.1:5000

Set MLFLOW_TRACKING_URI to use a shared tracking server instead (Databricks, Azure ML, SageMaker or
self-hosted).
"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FEEDS = ROOT / "99_Executive_Rollup" / "artifacts"
os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "true")  # no usage data leaves the institution
os.environ.setdefault("DO_NOT_TRACK", "1")

MODELS = {
    "BP1": {
        "name": "ccr-bp1-pd",
        "files": [
            "BP1_Corporate_PD_Scoring/models/champion.json",
            "BP1_Corporate_PD_Scoring/models/final_*.joblib",
        ],
        "metrics": {
            "test_auc": "headline.test_auc",
            "altman_auc": "headline.altman_auc",
            "uplift_vs_altman": "headline.uplift",
            "cv_auc": "headline.cv_auc",
            "psi": "headline.psi",
            "latency_ms_p95": "headline.latency_ms_p95",
        },
    },
    "BP2": {
        "name": "ccr-bp2-rating-scale",
        "files": ["BP2_Rating_Master_Scale_Calibration/models/master_scale.json"],
        "metrics": {
            "grade_auc": "test.auc_grade",
            "calibration_slope": "test.slope",
            "max_grade_share": "test.max_share",
            "hhi": "test.hhi",
            "grade_psi": "test.psi_grade",
        },
    },
    "BP3": {
        "name": "ccr-bp3-ecl",
        "files": ["BP3_IFRS9_CECL_Expected_Credit_Loss/models/ecl_model.json"],
        "metrics": {
            "stage2_share": "staging.stage2_share",
            "stage2_capture": "staging.capture",
            "avg_ecl_ifrs9_usd_dev_lgd": "provision.average_ecl_ifrs9",
            "avg_cecl_usd_dev_lgd": "provision.average_cecl",
        },
    },
    "BP4": {
        "name": "ccr-bp4-early-warning",
        "files": ["BP4_Corporate_Early_Warning_System/models/ews_model.json"],
        "metrics": {"alert_share": "alert_share", "capture": "capture", "lift": "lift.lift", "psi": "psi"},
    },
    "BP5": {
        "name": "ccr-bp5-lgd",
        "files": ["BP5_SBA_Loss_Calibration/models/lgd_model.json"],
        "metrics": {
            "central_lgd": "central_lgd",
            "test_lgd_realised": "test.lgd_realised",
            "test_lgd_predicted": "test.lgd_predicted",
            "portfolio_error": "test.portfolio_error",
            "segment_spearman": "test.segment_spearman",
            "skill_vs_mean": "test.skill",
        },
    },
    "BP6": {
        "name": "ccr-bp6-capital",
        "files": ["BP6_Capital_Stress_Testing/models/capital_model.json"],
        "metrics": {
            "capital_airb_usd": "average_book.capital_k_airb_usd",
            "rwa_airb_usd": "average_book.rwa_airb_floored_usd",
            "exposure_usd": "average_book.exposure_usd",
        },
    },
}


def _get(d: dict, path: str):
    for k in path.split("."):
        if not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


def summarise(bp: str, feed: dict) -> dict:
    """Parameters, metrics and tags for one business problem, from its rollup feed."""
    spec = MODELS[bp]
    verdict = str(feed.get("verdict") or feed.get("status") or "")
    crit = str(feed.get("criteria_met") or "")
    m = re.match(r"(\d+) of (\d+)", crit)
    if not m:  # BP1's feed records the validation status; the rollup's scorecard holds its count
        summ = FEEDS / "99_Executive_Rollup_summary.json"
        if summ.exists():
            row = next(
                (r for r in json.loads(summ.read_text("utf-8")).get("scorecard", []) if r.get("bp") == bp), {}
            )
            m = re.match(r"(\d+) of (\d+)", str(row.get("criteria") or ""))
    metrics = {
        k: float(v) for k, p in spec["metrics"].items() if isinstance(v := _get(feed, p), (int, float))
    }
    if m:
        metrics["criteria_met"], metrics["criteria_total"] = float(m.group(1)), float(m.group(2))
    validated = bool(feed.get("validated", "VALIDATED" in verdict and "CONDITIONS" not in verdict))
    params = {
        k: str(feed[k])[:250]
        for k in (
            "model_id",
            "champion",
            "policy_version",
            "policy_sha256",
            "content_sha256",
            "model_sha256",
            "data_version",
        )
        if feed.get(k)
    }
    tags = {
        "business_problem": bp,
        "title": str(feed.get("title", "")),
        "verdict": verdict[:250],
        "validated": str(validated).lower(),
        "governance": "SR 26-2 aligned (successor to SR 11-7); thresholds frozen before modelling",
        "data": "public academic and government data - not bank data",
    }
    return {"params": params, "metrics": metrics, "tags": tags, "validated": validated}


def files_of(bp: str) -> list[Path]:
    out: list[Path] = []
    for pattern in MODELS[bp]["files"]:
        out += sorted(ROOT.glob(pattern))
    return out


def register(tracking_uri: str, experiment: str = "corporate-credit-riskiq") -> list[dict]:
    import mlflow
    from mlflow.tracking import MlflowClient

    mlflow.set_tracking_uri(tracking_uri)
    if mlflow.get_experiment_by_name(experiment) is None:
        mlflow.create_experiment(experiment, artifact_location=(ROOT / "mlops" / "mlruns").as_uri())
    mlflow.set_experiment(experiment)
    client = MlflowClient()
    results = []
    for bp in MODELS:
        feed_p = FEEDS / f"{bp}_rollup.json"
        if not feed_p.exists():
            raise FileNotFoundError(f"{feed_p} missing - run {bp}_04 and {bp}_05 first")
        s = summarise(bp, json.loads(feed_p.read_text(encoding="utf-8")))
        files = files_of(bp)
        if not files:
            raise FileNotFoundError(f"no model files found for {bp}: {MODELS[bp]['files']}")
        name = MODELS[bp]["name"]
        with mlflow.start_run(run_name=f"{bp} {s['tags']['title']}") as run:
            mlflow.log_params(s["params"])
            mlflow.log_metrics(s["metrics"])
            mlflow.set_tags(s["tags"])
            for f in files:
                mlflow.log_artifact(str(f), artifact_path="model")
            mlflow.log_dict(s, "governance/summary.json")
            source = f"{run.info.artifact_uri}/model"
        try:
            client.create_registered_model(
                name, tags={"business_problem": bp}, description=s["tags"]["title"]
            )
        except Exception:  # already registered on a previous run
            pass
        mv = client.create_model_version(name, source=source, run_id=run.info.run_id, tags=s["tags"])
        alias = "champion" if s["validated"] else "conditional"
        client.set_registered_model_alias(name, alias, mv.version)
        results.append(
            {"bp": bp, "model": name, "version": mv.version, "alias": alias, "metrics": len(s["metrics"])}
        )
        print(f"{bp}: {name} v{mv.version} @{alias} - {len(s['metrics'])} metrics, {len(files)} file(s)")
    return results


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    default = os.environ.get("MLFLOW_TRACKING_URI", f"sqlite:///{(ROOT / 'mlops' / 'mlflow.db').as_posix()}")
    ap.add_argument("--tracking-uri", default=default)
    args = ap.parse_args()
    register(args.tracking_uri)


if __name__ == "__main__":
    main()
