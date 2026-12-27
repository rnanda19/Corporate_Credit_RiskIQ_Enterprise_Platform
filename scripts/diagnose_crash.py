"""Find which library crashes the Jupyter kernel (BP1_02 section 4).

Each test runs in its OWN Python process, so a crash cannot kill your notebook: the test is reported as
CRASHED with the Windows exit code instead. Run from a notebook cell:

    import subprocess, sys
    r = subprocess.run([sys.executable, r"C:\\Users\\rnand\\Documents\\Corporate Credit Risk IQ\\scripts\\diagnose_crash.py"],  # noqa: E501
                       capture_output=True, text=True)
    print(r.stdout[-8000:], r.stderr[-3000:])
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = sorted((ROOT / "data" / "features").glob("bp1_dev_*.parquet"))
CACHE_P = str(CACHE[-1]) if CACHE else ""

SETUP = f"""
import os, sys, numpy as np
os.environ.setdefault("OMP_NUM_THREADS", "14")
rng = np.random.default_rng(42)
X = rng.normal(size=(55744, 30)); y = (rng.random(55744) < 0.007).astype(int)
sys.path.insert(0, r"{ROOT / 'src'}")
"""

TESTS = {
    "01 numpy matrix maths (BLAS)": "Z = X.T @ X; print('ok', Z.shape)",
    "02 scipy L-BFGS optimiser": "from scipy.optimize import minimize; r = minimize(lambda w: ((X[:2000] @ w) ** 2).sum(), np.ones(30), method='L-BFGS-B'); print('ok', r.success)",  # noqa: E501
    "03 sklearn logistic regression": "from sklearn.linear_model import LogisticRegression; m = LogisticRegression(C=0.1, max_iter=2000).fit(X, y); print('ok', m.n_iter_)",  # noqa: E501
    "04 BP1 exact step: real features -> preprocessor -> logistic": f"""
import pandas as pd, json
from ccr_model import bp1
dev = pd.read_parquet(r"{CACHE_P}")
tr = dev[dev.split == 'train']
feats = [c for c in ['tl_to_ta','mv_to_tl','roa','current_ratio','wc_to_ta','re_to_ta','ebit_to_ta','net_margin','log_market_value','altman_z_public','liabilities_exceed_assets','negative_ebitda','debt_to_ebitda_pos','ltd_to_ta','log_total_assets','quick_ratio','mv_growth','delta_tl_to_ta'] if c in dev.columns]  # noqa: E501
prep = bp1.fit_preprocessor(tr, feats); z = bp1.transform(tr, prep)
from sklearn.linear_model import LogisticRegression
m = LogisticRegression(C=0.03, max_iter=2000).fit(z, tr.target_1y.values); print('ok', z.shape, m.n_iter_)
""",
    "05 pandas rank + correlation (feature selection)": "import pandas as pd; d = pd.DataFrame(X).rank(pct=True); print('ok', round(float(d.corrwith(d[0]).abs().sum()), 3))",  # noqa: E501
    "06 LightGBM monotone": "import lightgbm as lgb; b = lgb.train({'objective':'binary','verbosity':-1,'num_threads':10,'monotone_constraints':[1]*15+[0]*15}, lgb.Dataset(X.astype(np.float32), y), 100); print('ok', b.num_trees())",  # noqa: E501
    "07 XGBoost hist": "import xgboost as xgb; b = xgb.train({'tree_method':'hist','nthread':4,'objective':'binary:logistic'}, xgb.DMatrix(X, label=y), 100); print('ok')",  # noqa: E501
    "08 CatBoost": "from catboost import CatBoostClassifier; m = CatBoostClassifier(iterations=100, thread_count=4, verbose=False, allow_writing_files=False).fit(X, y); print('ok')",  # noqa: E501
    "09 EBM (interpret)": "from interpret.glassbox import ExplainableBoostingClassifier as E; m = E(outer_bags=2, interactions=0, n_jobs=4).fit(X[:20000], y[:20000]); print('ok')",  # noqa: E501
    "10 LightGBM then logistic in one process": "import lightgbm as lgb; lgb.train({'objective':'binary','verbosity':-1,'num_threads':10}, lgb.Dataset(X.astype(np.float32), y), 50); from sklearn.linear_model import LogisticRegression; LogisticRegression(max_iter=500).fit(X, y); print('ok')",  # noqa: E501
    "11 loaded thread libraries (OpenMP / BLAS)": "import sklearn, scipy, lightgbm, xgboost, catboost; from threadpoolctl import threadpool_info; [print(i.get('user_api'), i.get('internal_api'), i.get('version'), os.path.basename(i.get('filepath',''))) for i in threadpool_info()]",  # noqa: E501
}


def main() -> None:
    import platform

    print(f"Python {platform.python_version()} | {sys.executable}")
    print(f"Feature cache: {'found' if CACHE_P else 'NOT FOUND (run BP1_02 section 2 once)'}\n")
    for name, code in TESTS.items():
        prog = SETUP + textwrap.dedent(code)
        try:
            r = subprocess.run([sys.executable, "-c", prog], capture_output=True, text=True, timeout=600)
        except subprocess.TimeoutExpired:
            print(f"{name:58s} TIMEOUT (> 600 s)")
            continue
        code_u = r.returncode & 0xFFFFFFFF
        if r.returncode == 0:
            print(f"{name:58s} OK   {r.stdout.strip().splitlines()[-1][:80] if r.stdout.strip() else ''}")
            if name.startswith("11"):
                print(textwrap.indent(r.stdout.strip(), "      "))
        else:
            kind = {
                0xC0000005: "ACCESS VIOLATION (native crash)",
                0xC0000409: "STACK BUFFER OVERRUN (native abort)",  # noqa: E501
                3: "ABORT (often 'OMP: Error #15' duplicate OpenMP)",
                0xC000001D: "ILLEGAL INSTRUCTION",
            }.get(
                code_u, ""
            )  # noqa: E501
            print(f"{name:58s} CRASHED  exit code {code_u:#x} {kind}")
            tail = (r.stderr or r.stdout).strip().splitlines()[-6:]
            print(textwrap.indent("\n".join(tail), "      "))


if __name__ == "__main__":
    main()
