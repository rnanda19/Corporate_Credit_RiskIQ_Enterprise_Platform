"""
Corporate Credit RiskIQ - config-driven gold data pipeline.

Bronze (raw, immutable)  ->  Silver (canonical obligor-year schema, reporting unit, repaired)
->  Gold (default events, horizon targets, censoring, point-in-time features, lineage).

Everything source-specific lives in config/sources/<source>.json; everything a bank would tune
(default definition, filing lag, horizons, splits, gates) lives in config/pipeline_config.json;
data-quality rules live in config/dq_rules.json. A new data feed needs a new mapping file, not code.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

PIPELINE_VERSION = "1.1.0"
UNIT_FACTOR_TO_MILLIONS = {"units": 1e-6, "thousands": 1e-3, "millions": 1.0, "billions": 1e3}
LINE_ITEMS = [
    "current_assets",
    "total_assets",
    "inventory",
    "total_receivables",
    "total_current_liabilities",
    "total_liabilities",
    "total_long_term_debt",
    "retained_earnings",
    "net_sales",
    "cost_of_goods_sold",
    "gross_profit",
    "total_operating_expenses",
    "depreciation_and_amortization",
    "ebit",
    "ebitda",
    "net_income",
    "market_value_equity",
]


# ----------------------------------------------------------------------------- config / bronze
def load_json(path):
    return json.loads(Path(path).read_text())


def load_configs(config_dir, source_file):
    config_dir = Path(config_dir)
    cfg = load_json(config_dir / "pipeline_config.json")
    contract = load_json(config_dir / "data_contract.json")
    rules = load_json(config_dir / "dq_rules.json")
    source = load_json(config_dir / "sources" / source_file)
    return cfg, contract, rules, source


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(chunk), b""):
            h.update(b)
    return h.hexdigest()


def sha256_text(s):
    return hashlib.sha256(s.encode()).hexdigest()


def locate(search_dirs, pattern):
    for d in search_dirs:
        d = Path(d)
        if not d.exists():
            continue
        hits = sorted(d.glob(pattern)) or sorted(d.glob(f"*/{pattern}"))
        if hits:
            return hits[0]
    return None


def locate_dir(search_dirs, name, must_contain):
    for d in search_dirs:
        d = Path(d)
        for cand in (d / name, *d.glob(f"*/{name}")):
            if (cand / must_contain).exists():
                return cand
    return None


def bronze_manifest(files, label_fn):
    return [{"file": label_fn(f), "bytes": Path(f).stat().st_size, "sha256": sha256_file(f)} for f in files]


# ----------------------------------------------------------------------------- ingest (Silver)
def ingest(raw_str: pd.DataFrame, source: dict, cfg: dict):
    """Map a raw source extract into the canonical obligor-year schema, in reporting-currency millions.

    Returns (panel, ambiguous_mask) - ambiguous_mask marks cells whose unit could not be determined
    with certainty from the source itself (only those cells may later be moved by a repair rule).
    """
    cmap = source["column_map"]
    missing = [
        c
        for c in list(cmap) + [source["id_column"], source["fiscal_year_column"]]
        if c not in raw_str.columns
    ]
    if missing:
        raise ValueError(f"Source extract is missing mapped columns: {missing}")
    bad_num = [
        c
        for c in cmap
        if not raw_str[c].astype(str).str.fullmatch(r"\s*-?\d+(\.\d+)?([eE][-+]?\d+)?\s*|").all()
    ]
    if bad_num:
        raise ValueError(f"Non-numeric text in financial columns: {bad_num}")

    df = pd.DataFrame({"src_row": np.arange(len(raw_str))})
    salt = source.get("id_salt", "")
    ids = raw_str[source["id_column"]].astype(str)
    df["obligor_id"] = (
        ids
        if source.get("id_is_pseudonymised", False)
        else ids.map(lambda s: "OB_" + sha256_text(salt + s)[:16])
    )
    df["fiscal_year"] = raw_str[source["fiscal_year_column"]].astype(float).astype(int)

    pit = cfg["point_in_time"]
    if source.get("fiscal_year_end_column"):
        df["fiscal_year_end"] = pd.to_datetime(raw_str[source["fiscal_year_end_column"]])
        df["fye_assumed"] = np.int8(0)
    else:
        md = pit["default_fiscal_year_end_month_day"]
        df["fiscal_year_end"] = pd.to_datetime(df["fiscal_year"].astype(str) + "-" + md)
        df["fye_assumed"] = np.int8(1)
    if source.get("filing_date_column"):
        df["statement_available_date"] = pd.to_datetime(raw_str[source["filing_date_column"]])
        df["available_date_assumed"] = np.int8(0)
    else:
        df["statement_available_date"] = df["fiscal_year_end"] + pd.Timedelta(
            days=int(pit["statement_availability_lag_days"])
        )
        df["available_date_assumed"] = np.int8(1)
    df["currency"] = source.get("currency", cfg["reporting_currency"])
    for canon, col in source.get("industry_columns", {}).items():
        df[canon] = raw_str[col].astype(str) if col in raw_str.columns else pd.NA

    raw_cols = list(cmap)
    V = raw_str[raw_cols].replace("", np.nan).astype(float).to_numpy()
    rule = source["unit_rule"]
    if rule["type"] == "mixed_scale_by_decimal":
        is_dec = np.abs(np.mod(V, 1.0)) > 1e-9
        f_dec = UNIT_FACTOR_TO_MILLIONS[rule["decimal_cells_unit"]]
        f_int = UNIT_FACTOR_TO_MILLIONS[rule["whole_number_cells_unit"]]
        A = np.where(is_dec, V * f_dec, V * f_int)
        ambiguous = ~is_dec
    elif rule["type"] == "fixed":
        A = V * UNIT_FACTOR_TO_MILLIONS[rule["unit"]]
        ambiguous = np.ones_like(A, dtype=bool)  # keying-in-wrong-unit errors are possible anywhere
    else:
        raise ValueError(f"Unknown unit_rule type {rule['type']}")
    for j, c in enumerate(raw_cols):
        df[cmap[c]] = A[:, j]
    amb = pd.DataFrame(ambiguous, columns=[cmap[c] for c in raw_cols])
    for li in LINE_ITEMS:
        if li not in df.columns:
            df[li] = np.nan
            amb[li] = False
    order = np.lexsort((df.src_row.to_numpy(), df.fiscal_year.to_numpy(), df.obligor_id.to_numpy()))
    df = df.iloc[order].reset_index(drop=True)
    amb = amb.iloc[order].reset_index(drop=True)
    return df, amb


# ----------------------------------------------------------------------------- repairs
def _close(a, b, cfg):
    t = cfg["tolerance"]
    return np.isclose(a, b, rtol=t["relative"], atol=t["absolute"])


def _neighbour_median(values, groups):
    s = pd.Series(values)
    prv = s.groupby(groups).shift(1).to_numpy()
    nxt = s.groupby(groups).shift(-1).to_numpy()
    with np.errstate(all="ignore"):
        return np.nanmedian(np.vstack([prv, nxt]), axis=0)


def _log_gap(a, b):
    with np.errstate(all="ignore"):
        return abs(np.log10(abs(a) + 1e-9) - np.log10(abs(b) + 1e-9))


def identity_rules(rules):
    return [r for r in rules["rules"] if r["type"] == "identity"]


def _eval_identity(df, r, cfg):
    rhs = np.zeros(len(df))
    for sign, f in r["rhs"]:
        rhs = rhs + (df[f].to_numpy() if sign == "+" else -df[f].to_numpy())
    return _close(df[r["lhs"]].to_numpy(), rhs, cfg)


def repair(panel: pd.DataFrame, ambiguous: pd.DataFrame, rules: dict, cfg: dict):
    """Single-cell x1000 repairs, applied CHRONOLOGICALLY (one fiscal year at a time, oldest first).

    Year t is repaired using the obligor's already-repaired earlier year and its next year as it
    stands. Production intake of a new year therefore runs exactly the same steps on exactly the same
    information as the build did for the latest year - build and intake cannot drift apart.
    Only scale-ambiguous cells move; every move is registered."""
    rp = cfg["repairs"]
    df = panel.copy()
    groups = pd.Series(df["obligor_id"].to_numpy())
    years = df["fiscal_year"].to_numpy()
    reg = []
    lo, hi, mn = rp["neighbour_ratio_low"], rp["neighbour_ratio_high"], rp["neighbour_min_abs"]
    sign_crossing = set(rp.get("sign_crossing_fields", []))
    id_rules = identity_rules(rules)
    bound_rules = [r for r in rules["rules"] if r["type"] == "bound"]
    tol = cfg["tolerance"]["absolute"]
    scales = (1000.0, 0.001) if rp.get("allow_divide", False) else (1000.0,)

    def log(i, col, old, new, rule):
        reg.append(
            {
                "src_row": int(df.at[i, "src_row"]),
                "obligor_id": df.at[i, "obligor_id"],
                "fiscal_year": int(df.at[i, "fiscal_year"]),
                "variable": col,
                "value_before_musd": float(old),
                "value_after_musd": float(new),
                "rule": rule,
            }
        )

    def neighbours(f):
        s_ = pd.Series(df[f].to_numpy(dtype=float))
        return s_.groupby(groups).shift(1).to_numpy(), s_.groupby(groups).shift(-1).to_numpy()

    for y in np.unique(years):
        in_year = years == y
        # ---- 1) identity repair for this year's rows
        if rp.get("identity_repair", True):
            for r in id_rules:
                fields = [r["lhs"]] + [f for _, f in r["rhs"]]
                signs = [1.0] + [1.0 if s == "+" else -1.0 for s, _ in r["rhs"]]
                bad = np.where(in_year & ~_eval_identity(df, r, cfg))[0]
                if len(bad) == 0:
                    continue
                meds = {}
                for f in fields:
                    pv, nx = neighbours(f)
                    with np.errstate(all="ignore"):
                        meds[f] = np.nanmedian(np.vstack([pv, nx]), axis=0)
                for i in bad:
                    vals = np.array([df.at[i, f] for f in fields], dtype=float)
                    if not np.all(np.isfinite(vals)):
                        continue
                    opts = []
                    for w, f in enumerate(fields):
                        if not ambiguous.at[i, f]:
                            continue
                        for scale in scales:
                            v2 = vals.copy()
                            v2[w] *= scale
                            rhs = sum(sg * v for sg, v in zip(signs[1:], v2[1:]))
                            if bool(_close(np.array([v2[0]]), np.array([rhs]), cfg)[0]):
                                med = meds[f][i]
                                opts.append((_log_gap(v2[w], med) if np.isfinite(med) else 9.0, w, v2[w]))
                    opts.sort()
                    if len(opts) == 1 or (
                        len(opts) > 1 and opts[0][0] + rp["identity_choice_margin_log10"] < opts[1][0]
                    ):
                        _, w, newv = opts[0]
                        f = fields[w]
                        log(i, f, df.at[i, f], newv, f"identity_{r['id']}")
                        df.at[i, f] = newv
        # ---- 2) neighbour-year repair for this year's rows
        if rp.get("neighbour_repair", True):
            for f in LINE_ITEMS:
                x = df[f].to_numpy(dtype=float, copy=True)
                if np.all(np.isnan(x[in_year])):
                    continue
                prv, nxt = neighbours(f)
                with np.errstate(all="ignore"):
                    rp_ = np.abs(prv) / np.maximum(np.abs(x), 1e-12)
                    rn_ = np.abs(nxt) / np.maximum(np.abs(x), 1e-12)
                in_band = lambda q: (q > lo) & (q < hi)
                have_p = np.isfinite(prv) & (np.abs(prv) > mn)
                have_n = np.isfinite(nxt) & (np.abs(nxt) > mn)
                both = have_p & have_n & in_band(rp_) & in_band(rn_)
                one = (
                    (have_p ^ have_n)
                    & np.where(have_p, in_band(rp_), in_band(rn_))
                    & (f not in sign_crossing)
                )
                if f in sign_crossing:
                    both = both & (np.sign(prv) == np.sign(x)) & (np.sign(nxt) == np.sign(x))
                hit = in_year & ambiguous[f].to_numpy() & np.isfinite(x) & (np.abs(x) > 0) & (both | one)
                if not hit.any():
                    continue
                trial = df.loc[hit].copy()
                trial[f] = trial[f] * 1000.0
                ok = np.ones(int(hit.sum()), bool)
                for r in id_rules:
                    if f in [r["lhs"]] + [g for _, g in r["rhs"]]:
                        ok &= _eval_identity(trial, r, cfg) | ~_eval_identity(df.loc[hit], r, cfg)
                for r in bound_rules:
                    if f in (r["greater"], r["lesser"]):
                        before = (
                            df.loc[hit, r["greater"]].to_numpy() >= df.loc[hit, r["lesser"]].to_numpy() - tol
                        )
                        after = trial[r["greater"]].to_numpy() >= trial[r["lesser"]].to_numpy() - tol
                        ok &= after | ~before
                idx = np.where(hit)[0][ok]
                for i in idx:
                    log(i, f, x[i], x[i] * 1000.0, "neighbour_years_x1000")
                x[idx] = x[idx] * 1000.0
                df[f] = x
    register = pd.DataFrame(
        reg,
        columns=[
            "src_row",
            "obligor_id",
            "fiscal_year",
            "variable",
            "value_before_musd",
            "value_after_musd",
            "rule",
        ],
    )
    return df, register


def drop_duplicate_columns(df, source, cfg):
    out = {}
    for dup, keep in source.get("duplicate_columns", {}).items():
        if dup in df.columns and keep in df.columns:
            out[dup] = float(_close(df[dup].to_numpy(), df[keep].to_numpy(), cfg).mean())
            df = df.drop(columns=[dup])
    return df, out


# ----------------------------------------------------------------------------- DQ rules engine
def run_rules(df: pd.DataFrame, rules: dict, cfg: dict):
    res, crit_fail, warn_fail = [], np.zeros(len(df), bool), np.zeros(len(df), bool)
    t = cfg["tolerance"]["absolute"]
    for r in rules["rules"]:
        typ = r["type"]
        if typ == "unique":
            ok = ~df.duplicated(r["fields"], keep=False).to_numpy()
        elif typ == "not_null":
            ok = df[r["fields"]].notna().all(axis=1).to_numpy()
        elif typ == "identity":
            ok = _eval_identity(df, r, cfg)
            ok = ok | df[[r["lhs"]] + [f for _, f in r["rhs"]]].isna().any(axis=1).to_numpy()
        elif typ == "bound":
            g, lo_ = df[r["greater"]].to_numpy(), df[r["lesser"]].to_numpy()
            ok = (g >= lo_ - t) | np.isnan(g) | np.isnan(lo_)
        elif typ == "range":
            x = df[r["field"]].to_numpy(dtype=float)
            ok = np.isnan(x) | (
                ((x >= r["min"]) if "min" in r else True) & ((x <= r["max"]) if "max" in r else True)
            )
        elif typ == "timeliness":
            ok = (df["statement_available_date"] > df["fiscal_year_end"]).to_numpy()
        else:
            raise ValueError(f"Unknown rule type {typ}")
        ok = np.asarray(ok, bool)
        if r["severity"] == "critical":
            crit_fail |= ~ok
        else:
            warn_fail |= ~ok
        res.append(
            {
                "rule_id": r["id"],
                "dimension": r["dimension"],
                "severity": r["severity"],
                "type": typ,
                "description": r.get("description", ""),
                "rows_checked": int(len(ok)),
                "rows_failing": int((~ok).sum()),
                "pass_rate": float(ok.mean()) if len(ok) else 1.0,
            }
        )
    res_df = pd.DataFrame(res)
    dims = (
        res_df.groupby("dimension")
        .agg(
            rules=("rule_id", "size"),
            min_pass_rate=("pass_rate", "min"),
            mean_pass_rate=("pass_rate", "mean"),
        )
        .reset_index()
    )
    return res_df, dims, crit_fail, warn_fail


# ----------------------------------------------------------------------------- default events / targets
def build_events(raw_str, panel, source, cfg, events_file=None):
    ev = source["events"]
    allowed = set(cfg["default_definition"]["event_types_counted_as_default"])
    if ev["type"] == "status_column_company_level":
        st = pd.DataFrame(
            {
                "obligor_id": panel["obligor_id"].to_numpy(),
                "status": raw_str.loc[panel["src_row"].to_numpy(), ev["status_column"]].to_numpy(),
                "fiscal_year": panel["fiscal_year"].to_numpy(),
                "fiscal_year_end": panel["fiscal_year_end"].to_numpy(),
            }
        )
        failed = st[st.status == ev["default_value"]]
        last = (
            failed.groupby("obligor_id")
            .agg(last_fy=("fiscal_year", "max"), last_fye=("fiscal_year_end", "max"))
            .reset_index()
        )
        events = pd.DataFrame(
            {
                "obligor_id": last.obligor_id,
                "event_fiscal_year": last.last_fy + 1,
                "event_date": last.last_fye + pd.DateOffset(years=1),
                "event_date_approximate": np.int8(1),
                "event_type": ev["event_type"],
            }
        )
    elif ev["type"] == "event_table":
        e = pd.read_csv(events_file)
        events = pd.DataFrame(
            {
                "obligor_id": e[ev["id_column"]].astype(str),
                "event_date": pd.to_datetime(e[ev["event_date_column"]]),
                "event_type": e[ev["event_type_column"]].map(ev["event_type_map"]).fillna("unmapped"),
            }
        )
        events["event_fiscal_year"] = events.event_date.dt.year
        events["event_date_approximate"] = np.int8(0)
        events = events.sort_values("event_date").drop_duplicates("obligor_id", keep="first")
    else:
        raise ValueError(f"Unknown events type {ev['type']}")
    events["counts_as_default"] = events.event_type.isin(allowed).astype(np.int8)
    return events.reset_index(drop=True)


def build_targets(panel, events, cfg):
    df = panel.copy()
    dflt = events[events.counts_as_default == 1].set_index("obligor_id")
    df["company_defaulted"] = df.obligor_id.isin(dflt.index).astype(np.int8)
    efy = df.obligor_id.map(dflt["event_fiscal_year"])
    edate = df.obligor_id.map(dflt["event_date"])
    approx = df.obligor_id.map(dflt["event_date_approximate"]).fillna(1).astype(int)
    df["default_event_type"] = df.obligor_id.map(dflt["event_type"])
    df["years_to_default"] = efy - df.fiscal_year
    df["post_default_row"] = ((df.company_defaulted == 1) & (df.years_to_default <= 0)).astype(np.int8)
    end_year = int(cfg["splits"].get("data_end_year") or df.fiscal_year.max())
    last_fy = df.groupby("obligor_id")["fiscal_year"].transform("max")
    df["last_fiscal_year"] = last_fy.astype(np.int16)
    for h in cfg["default_definition"]["horizons_years"]:
        by_year = (df.company_defaulted == 1) & (df.years_to_default >= 1) & (df.years_to_default <= h)
        with np.errstate(all="ignore"):
            days = (edate - df.statement_available_date).dt.days
        by_date = (df.company_defaulted == 1) & (days > 0) & (days <= 365.25 * h)
        df[f"target_{h}y"] = np.where(approx == 1, by_year, by_date).astype(np.int8)
        df[f"target_{h}y_observable"] = ((df.fiscal_year + h <= end_year) | (df[f"target_{h}y"] == 1)).astype(
            np.int8
        )
    df["censored_exit_without_default"] = ((df.company_defaulted == 0) & (last_fy < end_year)).astype(np.int8)
    df["right_censored_end_of_data"] = ((df.company_defaulted == 0) & (last_fy == end_year)).astype(np.int8)
    sp = cfg["splits"]
    df["split"] = np.select(
        [df.fiscal_year <= sp["train_last_year"], df.fiscal_year <= sp["validation_last_year"]],
        ["train", "validation"],
        "test",
    )
    return df


# ----------------------------------------------------------------------------- features (point in time)
def _sdiv(a, b):
    a = np.asarray(a, float)
    b = np.asarray(b, float)
    with np.errstate(all="ignore"):
        return np.where(np.abs(b) > 1e-9, a / b, np.nan)


RATIO_SPECS = {
    "wc_to_ta": (lambda d: d.current_assets - d.total_current_liabilities, "total_assets"),
    "re_to_ta": ("retained_earnings", "total_assets"),
    "ebit_to_ta": ("ebit", "total_assets"),
    "mv_to_tl": ("market_value_equity", "total_liabilities"),
    "sales_to_ta": ("net_sales", "total_assets"),
    "tl_to_ta": ("total_liabilities", "total_assets"),
    "ltd_to_ta": ("total_long_term_debt", "total_assets"),
    "current_ratio": ("current_assets", "total_current_liabilities"),
    "quick_ratio": (lambda d: d.current_assets - d.inventory, "total_current_liabilities"),
    "roa": ("net_income", "total_assets"),
    "gross_margin": ("gross_profit", "net_sales"),
    "ebit_margin": ("ebit", "net_sales"),
    "net_margin": ("net_income", "net_sales"),
    "ebitda_to_tl": ("ebitda", "total_liabilities"),
    "debt_to_ebitda": ("total_long_term_debt", "ebitda"),
    "opex_to_sales": ("total_operating_expenses", "net_sales"),
    "receivables_to_sales": ("total_receivables", "net_sales"),
    "inventory_to_sales": ("inventory", "net_sales"),
}
LAGGED = ["wc_to_ta", "re_to_ta", "ebit_to_ta", "mv_to_tl", "tl_to_ta", "roa", "current_ratio", "net_margin"]


def build_features(df: pd.DataFrame) -> tuple[pd.DataFrame, list]:
    """Point-in-time features. Works on any canonical panel (history + new rows), so the same code
    runs at build time and at production intake. Lags come only from the obligor's own previous
    consecutive fiscal years; a gap gives NaN, never a bridged value."""
    d = df.sort_values(["obligor_id", "fiscal_year", "src_row"], kind="mergesort").reset_index(drop=True)
    feats = {}
    for name, (num, den) in RATIO_SPECS.items():
        n = num(d) if callable(num) else d[num]
        feats[name] = _sdiv(n, d[den])
    feats["log_total_assets"] = np.log1p(np.clip(d.total_assets, 0, None))
    feats["log_market_value"] = np.log1p(np.clip(d.market_value_equity, 0, None))
    feats["altman_z_public"] = (
        1.2 * feats["wc_to_ta"]
        + 1.4 * feats["re_to_ta"]
        + 3.3 * feats["ebit_to_ta"]
        + 0.6 * feats["mv_to_tl"]
        + 1.0 * feats["sales_to_ta"]
    )
    feats["zero_ltd"] = (d.total_long_term_debt == 0).astype(np.int8)
    feats["zero_inventory"] = (d.inventory == 0).astype(np.int8)
    feats["liabilities_exceed_assets"] = (d.total_liabilities > d.total_assets).astype(np.int8)
    feats["negative_ebitda"] = (d.ebitda < 0).astype(np.int8)
    F = pd.DataFrame(feats)
    tmp = pd.concat(
        [d[["obligor_id", "fiscal_year", "net_sales", "total_assets", "market_value_equity"]], F], axis=1
    )
    g = tmp.groupby("obligor_id", sort=False)
    for k in (1, 2):
        consecutive = (tmp.fiscal_year - g["fiscal_year"].shift(k)) == k
        F[f"has_lag{k}"] = consecutive.astype(np.int8)
        for f in LAGGED:
            F[f"{f}_lag{k}"] = np.where(consecutive, g[f].shift(k), np.nan)
    c1 = F["has_lag1"] == 1
    for f, src in (
        ("sales_growth", "net_sales"),
        ("asset_growth", "total_assets"),
        ("mv_growth", "market_value_equity"),
    ):
        prev = np.where(c1, g[src].shift(1), np.nan)
        F[f] = _sdiv(tmp[src] - prev, np.abs(prev))
    F["delta_tl_to_ta"] = F["tl_to_ta"] - F["tl_to_ta_lag1"]
    F["delta_roa"] = F["roa"] - F["roa_lag1"]
    F["years_in_panel"] = (tmp.fiscal_year - g["fiscal_year"].transform("min")).astype(np.int16)
    out = pd.concat([d, F], axis=1)
    return out, list(F.columns)


def point_in_time_proof(df):
    prev = df.groupby("obligor_id", sort=False)["fiscal_year"].shift(1)
    return bool(((df["has_lag1"] == 0) | (prev < df["fiscal_year"])).all())


# ------------------------------------------------------------- referee (optional, source-specific)
def referee_lombardo(gold, paper_dir, source, cfg):
    rf = source["referee"]
    parts = []
    for s in ("train", "validation", "test"):
        f = Path(paper_dir) / f"financial_{s}.csv"
        if f.exists():
            d = pd.read_csv(f)
            d["paper_split"] = s
            parts.append(d)
    paper = pd.concat(parts, ignore_index=True)
    nm = rf.get("name_map", {})
    paper = paper.rename(
        columns={f"{p}{a}": f"{p}{b}" for a, b in nm.items() for p in rf["lookback_prefixes"].values()}
    )
    latest = gold[gold.fiscal_year == gold.groupby("obligor_id")["fiscal_year"].transform("max")]
    key = lambda d, pre: list(
        zip(
            d[pre + "total_assets"].round(3),
            d[pre + "net_sales"].round(3),
            d[pre + "current_assets"].round(3),
            d["fyear" if pre else "fiscal_year"],
        )
    )
    lat = latest.assign(k=key(latest, "")).drop_duplicates("k", keep=False)
    pap = paper.assign(k=key(paper, rf["lookback_prefixes"]["0"])).drop_duplicates("k", keep=False)
    xw = pap[[rf["id_column"], "fyear", "paper_split", rf["label_column"], "k"]].merge(
        lat[["k", "obligor_id"]], on="k"
    )
    xw = xw.rename(columns={rf["id_column"]: "paper_id", rf["label_column"]: "paper_label"}).drop(columns="k")
    gi = gold.set_index(["obligor_id", "fiscal_year"])
    rows = []
    vars_ = [v for v in LINE_ITEMS if f"3_{v}" in paper.columns]
    for lag, pre in rf["lookback_prefixes"].items():
        mm = xw.merge(
            paper[[rf["id_column"]] + [pre + v for v in vars_]], left_on="paper_id", right_on=rf["id_column"]
        )
        idx = list(zip(mm.obligor_id, mm.fyear - int(lag)))
        keep = np.array([i in gi.index for i in idx], bool)
        if not keep.any():
            continue
        ours = gi.loc[[i for i, k in zip(idx, keep) if k]]
        mm = mm[keep]
        for v in vars_:
            ok = _close(ours[v].to_numpy(), mm[pre + v].to_numpy(), cfg)
            rows.append({"variable": v, "cells": int(len(ok)), "agree": int(ok.sum())})
    agree = pd.DataFrame(rows).groupby("variable", sort=False)[["cells", "agree"]].sum()
    agree["agreement_pct"] = (agree.agree / agree.cells * 100).round(3)
    lab = xw.merge(
        gold.loc[gold.fiscal_year == gold.last_fiscal_year, ["obligor_id", "target_1y"]], on="obligor_id"
    )
    label_agreement = (
        float(((lab.paper_label == rf["label_default_value"]).astype(int) == lab.target_1y).mean())
        if len(lab)
        else float("nan")
    )
    return xw, agree.reset_index(), label_agreement


def text_layer_lombardo(paper_dir, xwalk, source):
    items = source["referee"].get("text_items", {})
    parts = []
    for s in ("train", "validation", "test"):
        for it, nm in items.items():
            f = Path(paper_dir) / f"{s}_documents" / f"{it}.csv"
            if not f.exists():
                continue
            d = pd.read_csv(f, engine="python")
            d["chunk_order"] = np.arange(len(d))
            a = (
                d.sort_values([d.columns[0], "chunk_order"], kind="mergesort")
                .groupby(d.columns[0])
                .agg(text=("text", lambda t: " ".join(map(str, t))), n_chunks=("text", "size"))
                .reset_index()
                .rename(columns={d.columns[0]: "paper_id"})
            )
            a["item"], a["paper_split"] = nm, s
            parts.append(a)
    if not parts:
        return pd.DataFrame()
    t = pd.concat(parts, ignore_index=True)
    t["n_chars"] = t.text.str.len()
    t = t.merge(
        xwalk[["paper_id", "obligor_id", "fyear"]].rename(columns={"fyear": "fiscal_year"}),
        on="paper_id",
        how="left",
    )
    t["text_year_assumed"] = np.int8(1)
    return t


# ----------------------------------------------------------------------------- audits / monitoring
def id_audit(gold, readme_entities=None):
    yrs = gold.groupby("obligor_id")["fiscal_year"].agg(["min", "max", "size"])
    sig = gold.loc[
        gold.total_assets.abs() > 1,
        ["fiscal_year", "total_assets", "net_sales", "current_assets", "total_liabilities"],
    ].round(3)
    dup = sig[sig.duplicated(keep=False)]
    shared = (
        gold.loc[dup.index].groupby(list(sig.columns))["obligor_id"].nunique()
        if len(dup)
        else pd.Series(dtype=int)
    )
    return {
        "obligor_ids": int(gold.obligor_id.nunique()),
        "source_stated_entities": readme_entities,
        "obligors_with_year_gaps": int(((yrs["max"] - yrs["min"] + 1) != yrs["size"]).sum()),
        "single_year_obligors": int((yrs["size"] == 1).sum()),
        "firm_years_with_identical_financials_under_different_ids": int((shared > 1).sum()),
    }


def drift_baseline(gold, features, cfg):
    b = cfg["drift_baseline"]
    ref = gold[gold.split == b["split"]]
    out = {}
    for f in [f for f in features if f not in set(b.get("exclude", []))]:
        x = ref[f].replace([np.inf, -np.inf], np.nan).dropna()
        if x.nunique() < 3:
            continue
        edges = np.unique(np.quantile(x, np.linspace(0, 1, b["bins"] + 1)))
        if len(edges) < 3:
            continue
        cnt = np.histogram(np.clip(x, edges[0], edges[-1]), bins=edges)[0]
        out[f] = {
            "edges": edges.tolist(),
            "ref_share": (cnt / cnt.sum()).tolist(),
            "missing_share": float(ref[f].isna().mean()),
        }
    return out


def psi(baseline, new_values):
    """Population Stability Index of new values against a stored baseline (warn >0.10, alert >0.25)."""
    x = pd.Series(new_values).replace([np.inf, -np.inf], np.nan).dropna().to_numpy()
    e = np.array(baseline["edges"])
    if len(x) == 0:
        return float("nan")
    a = np.histogram(np.clip(x, e[0], e[-1]), bins=e)[0] / len(x)
    r = np.array(baseline["ref_share"])
    a, r = np.clip(a, 1e-6, None), np.clip(r, 1e-6, None)
    return float(np.sum((a - r) * np.log(a / r)))


def data_version(manifest, config_texts):
    blob = json.dumps(manifest, sort_keys=True) + "".join(config_texts) + PIPELINE_VERSION
    return "dv_" + sha256_text(blob)[:12]


# ----------------------------------------------------------------------------- production intake
def transform_new(new_raw_str, history_gold, source, cfg, rules, baseline=None):
    """Production intake for a new reporting year: same mapping, units, repairs, rules and features
    as the build, using the stored gold history for lags. Targets are NOT built (the future is unknown)."""
    panel, amb = ingest(new_raw_str, source, cfg)
    panel, _ = drop_duplicate_columns(panel, source, cfg)
    amb = amb[[c for c in amb.columns if c in panel.columns]]
    panel["src_row"] = panel["src_row"] + 10_000_000
    hist = history_gold[[c for c in panel.columns if c in history_gold.columns]].copy()
    hist_amb = pd.DataFrame(False, index=hist.index, columns=amb.columns)
    both = pd.concat([hist, panel], ignore_index=True)
    both_amb = pd.concat([hist_amb, amb], ignore_index=True)
    order = np.lexsort((both.src_row.to_numpy(), both.fiscal_year.to_numpy(), both.obligor_id.to_numpy()))
    both, both_amb = both.iloc[order].reset_index(drop=True), both_amb.iloc[order].reset_index(drop=True)
    fixed, register = repair(both, both_amb, rules, cfg)
    feat, fcols = build_features(fixed)
    new = feat[feat.src_row >= 10_000_000].copy()
    res, dims, crit, warn = run_rules(new, rules, cfg)
    new["dq_critical_fail"], new["dq_warning_fail"] = crit.astype(np.int8), warn.astype(np.int8)
    drift = {f: psi(baseline[f], new[f]) for f in (baseline or {}) if f in new.columns}
    return new, register[register.src_row >= 10_000_000], res, drift
