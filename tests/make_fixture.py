"""Synthetic fixture in the exact layout of the Lombardo et al. (2022) files - for code testing only.
No real data. Injects the two real defects (mixed $K/$M units, company-level 'failed' label)."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

root = Path(sys.argv[1])
raw = root / "raw_datasets"
pap = raw / "dataset_paper"
for d in (raw, pap, pap / "train_documents", pap / "validation_documents", pap / "test_documents"):
    d.mkdir(parents=True, exist_ok=True)
rng = np.random.default_rng(42)
rows, prows = [], []
N = 600
for c in range(1, N + 1):
    start = int(rng.integers(1999, 2014))
    end = int(min(2018, start + rng.integers(3, 15)))
    failed = rng.random() < 0.10
    ta = rng.lognormal(6, 1.2)
    hist = []
    for y in range(start, end + 1):
        ta *= rng.lognormal(0.03, 0.1)
        ca = ta * rng.uniform(0.2, 0.6)
        inv = ca * rng.uniform(0, 0.4) * (rng.random() > 0.25)
        rec = ca * rng.uniform(0.1, 0.4)
        cl = ca * rng.uniform(0.3, 1.1)
        tl = max(cl, ta * rng.uniform(0.3, 1.2))
        ltd = (tl - cl) * rng.uniform(0, 1) * (rng.random() > 0.27)
        sales = ta * rng.uniform(0.4, 1.6)
        cogs = sales * rng.uniform(0.4, 0.8)
        gp = sales - cogs
        opex = sales * rng.uniform(0.7, 1.05)
        da = ta * rng.uniform(0.01, 0.06)
        ebit = sales - opex - da * rng.uniform(0, 0.5)
        ebitda = ebit + da
        ni = ebit * rng.uniform(0.4, 0.9)
        re = ta * rng.uniform(-0.5, 0.5)
        mv = ta * rng.lognormal(0, 0.6)
        v = [ca, ta, cogs, ltd, da, ebit, ebitda, gp, inv, cl, ni, re, rec, sales, mv, tl, sales, opex]
        v = [round(x, 3) for x in v]
        v[6] = round(v[5] + v[4], 3)
        v[7] = round(v[13] - v[2], 3)
        v[16] = v[13]
        hist.append((y, v))
    for y, v in hist:
        cells = []
        for j, x in enumerate(v):
            if j == 14 or rng.random() < 0.25:  # stored correctly in $M with decimals
                s = f"{x:.3f}".rstrip("0")
                if s.endswith("."):
                    s += "0"  # e.g. '300.0' - a true $M value that looks whole
                cells.append(s)
            else:  # decimal point lost -> $K whole number
                cells.append(str(int(round(x * 1000))))
        rows.append(
            [f"C_{c}", f"{float(y)}", "failed" if failed else "alive"]
            + cells
            + [rng.choice(list("DIEGBF")), str(int(rng.integers(10, 80)))]
        )
    if len(hist) >= 3:
        last = hist[-3:]
        rec = {"cik": f"C{c}", "fyear": last[-1][0], "status_label": "failed" if failed else "alive"}
        names = [
            "current_assets",
            "total_assets",
            "cost_of_goods_sold",
            "total_long_term_debt",
            "depreciation_and_amortization",
            "ebit",
            "ebitda",
            "gross_profit",
            "inventory",
            "total_current_liabilities",
            "net_income",
            "retained_earnings",
            "total_receivables",
            "total_revenue",
            "market_value",
            "total_liabilities",
            "net_sales",
            "total_operating_expenses",
        ]
        order = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 16, 14, 15, 13, 17]
        for pre, (_, v) in zip(("1_", "2_", "3_"), last):
            for n, j in zip(names, order):
                rec[pre + n] = v[j]
        prows.append(rec)
cols = (
    ["company_name", "fyear", "status_label"] + [f"X{i}" for i in range(1, 19)] + ["Division", "MajorGroup"]
)
pd.DataFrame(rows, columns=cols).to_csv(raw / "american_bankruptcy_dataset.csv", index=False)
P = pd.DataFrame(prows)
for s, m in (("train", P.fyear <= 2014), ("validation", P.fyear == 2015), ("test", P.fyear >= 2016)):
    P[m].to_csv(pap / f"financial_{s}.csv", index=False)
    ids = P[m].cik.tolist()[:40]
    for it in ("item_1", "item_5", "item_7"):
        pd.DataFrame(
            {
                "cik": ids * 2,
                "status": [0] * (2 * len(ids)),
                "text": ["synthetic text chunk"] * (2 * len(ids)),
            }
        ).to_csv(pap / f"{s}_documents" / f"{it}.csv", index=False)
print("fixture rows", len(rows), "paper rows", len(P))
