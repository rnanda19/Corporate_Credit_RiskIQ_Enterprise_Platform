"""Orchestrate the whole Corporate Credit Risk IQ pipeline with Prefect: data -> six business problems ->
rollup.

Each notebook runs as a Prefect task (retries, logs, run history, timings) in dependency order. Notebooks run
one at a time on purpose: every notebook already uses the machine's cores up to the 92% cap
(src/runtime/nb_runtime.py), so running two at once would overload a laptop. Executed copies are written to
orchestration/runs/<timestamp>/ - the notebooks in the repository are never modified.

    pip install prefect nbclient ipykernel
    python orchestration/pipeline_flow.py --plan                 # show the order, run nothing
    python orchestration/pipeline_flow.py --from BP3_01          # resume from a notebook
    python orchestration/pipeline_flow.py --only rollup          # one stage
    prefect server start  (optional)                             # dashboard of runs at http://127.0.0.1:4200
"""

from __future__ import annotations

import argparse
import datetime
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PREFECT_SERVER_ANALYTICS_ENABLED", "false")  # no usage data leaves the institution

BP_DIRS = {
    "BP1": "BP1_Corporate_PD_Scoring",
    "BP2": "BP2_Rating_Master_Scale_Calibration",
    "BP3": "BP3_IFRS9_CECL_Expected_Credit_Loss",
    "BP4": "BP4_Corporate_Early_Warning_System",
    "BP5": "BP5_SBA_Loss_Calibration",
    "BP6": "BP6_Capital_Stress_Testing",
}
STAGE_NAMES = {
    "01": "business_understanding_policy",
    "02": "modelling",
    "03": "validation_deployment",
    "04": "impact_reporting_packaging",
    "05": "executive_report",
}


def _bp(bp: str, stage: str) -> tuple[str, Path]:
    return f"{bp}_{stage}", ROOT / BP_DIRS[bp] / "notebooks" / f"{bp}_{stage}_{STAGE_NAMES[stage]}.ipynb"


def plan() -> list[tuple[str, Path, str]]:
    """(step id, notebook, stage group) in dependency order.

    Data platform first; BP1 -> BP2 -> BP3 / BP4 (they need the BP2 master scale); BP5 builds the real-loan
    LGD that BP6 locks and that the BP1-BP4 executive reports publish, so every notebook 05 of BP1-BP4 runs
    after BP5_05; BP6 needs BP2 and BP5; the rollup reads all six feeds last."""
    steps: list[tuple[str, Path, str]] = []
    plat = ROOT / "notebooks" / "00_Platform"
    for nb in ("00_environment_setup_platform_check", "01_gold_dataset_build", "02_sba_7a_raw_ingest"):
        steps.append((nb[:2] + "_platform", plat / f"{nb}.ipynb", "data"))
    for bp in ("BP1", "BP2", "BP3", "BP4"):
        for st in ("01", "02", "03", "04"):
            steps.append((*_bp(bp, st), bp))
    for st in ("01", "02", "03", "04", "05"):
        steps.append((*_bp("BP5", st), "BP5"))
    for bp in ("BP1", "BP2", "BP3", "BP4"):
        steps.append((*_bp(bp, "05"), bp))
    for st in ("01", "02", "03", "04", "05"):
        steps.append((*_bp("BP6", st), "BP6"))
    steps.append(
        ("rollup", ROOT / "99_Executive_Rollup" / "notebooks" / "99_Executive_Rollup.ipynb", "rollup")
    )
    return steps


def select(steps, start: str | None, only: str | None):
    if only:
        steps = [s for s in steps if s[0] == only or s[2] == only]
    if start:
        ids = [s[0] for s in steps]
        if start not in ids:
            raise SystemExit(f"--from {start}: not a step id ({', '.join(ids)})")
        steps = steps[ids.index(start) :]
    if not steps:
        raise SystemExit("nothing to run")
    return steps


def run_notebook(nb_path: str, out_dir: str, kernel: str, timeout_s: int) -> dict:
    """Execute one notebook with its own folder as the working directory; save the executed copy."""
    import nbformat
    from nbclient import NotebookClient

    p = Path(nb_path)
    nb = nbformat.read(p, as_version=4)
    t0 = time.perf_counter()
    client = NotebookClient(
        nb, timeout=timeout_s, kernel_name=kernel, resources={"metadata": {"path": str(p.parent)}}
    )
    try:
        client.execute()
    finally:
        out = Path(out_dir) / p.name
        out.parent.mkdir(parents=True, exist_ok=True)
        nbformat.write(nb, out)
    failed = [
        o
        for c in nb.cells
        if c.cell_type == "code"
        for o in c.get("outputs", [])
        if "[CHECK FAILED]" in str(o.get("text", ""))
    ]
    if failed:
        raise RuntimeError(f"{p.name}: a frozen check failed - see {out}")
    return {"notebook": p.name, "seconds": round(time.perf_counter() - t0, 1), "executed_copy": str(out)}


def build_flow():
    from prefect import flow, get_run_logger, task

    nb_task = task(run_notebook, name="run-notebook", retries=0, log_prints=True)

    @flow(name="corporate-credit-riskiq-pipeline", log_prints=True)
    def pipeline(steps: list, kernel: str = "python3", timeout_s: int = 7200) -> list:
        log = get_run_logger()
        run_dir = ROOT / "orchestration" / "runs" / datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        results = []
        for sid, nb, group in steps:
            log.info(f"{sid} ({group}) -> {Path(nb).name}")
            res = nb_task.with_options(name=f"{sid}")(str(nb), str(run_dir), kernel, timeout_s)
            results.append(res)
        log.info(f"{len(results)} notebooks run; executed copies in {run_dir}")
        return results

    return pipeline


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", action="store_true", help="print the run order and exit")
    ap.add_argument("--from", dest="start", help="step id to resume from, e.g. BP3_01")
    ap.add_argument("--only", help="one step id (e.g. BP6_05) or one group (data, BP1..BP6, rollup)")
    ap.add_argument("--kernel", default=os.environ.get("CCR_KERNEL", "python3"))
    ap.add_argument("--timeout", type=int, default=7200, help="seconds per notebook")
    args = ap.parse_args()
    steps = select(plan(), args.start, args.only)
    missing = [str(s[1].relative_to(ROOT)) for s in steps if not s[1].exists()]
    if missing:
        raise SystemExit("missing notebooks: " + ", ".join(missing))
    if args.plan:
        for i, (sid, nb, group) in enumerate(steps, 1):
            print(f"{i:2d}. {sid:<12} {group:<7} {nb.relative_to(ROOT)}")
        return
    build_flow()(steps, kernel=args.kernel, timeout_s=args.timeout)


if __name__ == "__main__":
    main()
