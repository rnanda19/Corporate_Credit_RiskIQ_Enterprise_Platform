"""BP5 Real-Loan Loss Calibration (SBA 7(a)) - shared library.

Used by the BP5 notebooks, the tests and the loss service, so the SBA files are mapped, cleaned and measured
the
same way everywhere. Data: U.S. Small Business Administration (SBA) 7(a) FOIA (Freedom of Information Act)
loan-level files from data.sba.gov (public domain). Borrower and lender names and addresses are never read.

Definitions (frozen in BP5_01):
  default            loan status CHGOFF (charged off)
  loss               gross charge-off amount (post charge-off recoveries are not published -> loss is
  conservative)
  EAD                approved amount (full commitment, 100% credit conversion factor) - policy 1.1.0
  LGD                loss / approved amount, capped to [0, 1] (no assumption)
  LGD upper bound    loss / scheduled level-payment balance at (charge-off date - workout lag), floored at
  the loss
                     (sensitivity only: SBA charges off years after default, often after the scheduled
                     maturity)
  lender loss        loss x (1 - SBA guaranteed share)
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from ccr_model import bp1

BP_FOLDER = "BP5_SBA_Loss_Calibration"
POLICY_REL = Path(BP_FOLDER) / "config" / "bp5_policy.json"
MODEL_REL = Path(BP_FOLDER) / "models" / "lgd_model.json"
RAW_REL = Path("raw_datasets") / "sba"
CERT_REL = Path("data") / "gold" / "sba"
SPLIT_FILES = {
    "development": "sba_7a_development.parquet",
    "test": "sba_7a_test.parquet",
    "recent": "sba_7a_recent.parquet",
}
ACCESS_LOG_REL = Path("governance") / "test_access_log.csv"

STATUS = {
    "PIF": "paid in full",
    "CHGOFF": "charged off",
    "EXEMPT": "open (status withheld by SBA)",
    "COMMIT": "approved, not yet disbursed",
    "CANCLD": "cancelled",
}
DISBURSED = ("PIF", "CHGOFF", "EXEMPT")
RESOLVED = ("PIF", "CHGOFF")

# canonical name -> accepted raw header names after normalisation (lower case, letters and digits only)
ALIASES = {
    "as_of_date": ("asofdate",),
    "program": ("program",),
    "gross_approval": ("grossapproval",),
    "sba_guaranteed": ("sbaguaranteedapproval", "sbaguaranteedapprovalamount", "sbaguaranteedamount"),
    "approval_date": ("approvaldate",),
    "approval_fy": ("approvalfiscalyear", "approvalfy"),
    "first_disbursement_date": ("firstdisbursementdate",),
    "processing_method": ("processingmethod", "deliverymethod"),
    "subprogram": ("subprogram", "subpgmdesc", "subprogramdescription"),
    "interest_rate": ("initialinterestrate",),
    "rate_type": ("fixedorvariableinterestind", "fixedorvariableinterestrate", "fixedorvariableind"),
    "term_months": ("terminmonths",),
    "naics": ("naicscode",),
    "franchise_code": ("franchisecode",),
    "project_state": ("projectstate",),
    "business_type": ("businesstype",),
    "business_age": ("businessage",),
    "loan_status": ("loanstatus",),
    "paid_in_full_date": ("paidinfulldate",),
    "charge_off_date": ("chargeoffdate",),
    "gross_charge_off": ("grosschargeoffamount", "grosschgoffamount", "grosschargeoff"),
    "revolver": ("revolverstatus",),
    "jobs": ("jobssupported",),
    "collateral": ("collateralind",),
    "sold_secondary": ("soldsecondmarketind", "soldsecmrktind"),
}
REQUIRED = (
    "gross_approval",
    "sba_guaranteed",
    "approval_date",
    "approval_fy",
    "term_months",
    "loan_status",
    "charge_off_date",
    "gross_charge_off",
)
# never read (privacy): borrower / lender names, streets, cities, zip codes, location ids
IDENTIFIER_HINTS = (
    "borrname",
    "borrstreet",
    "borrcity",
    "borrzip",
    "bankname",
    "bankstreet",
    "bankcity",
    "bankzip",
    "locationid",
    "bankfdicnumber",
    "bankncuanumber",
    "franchisename",
    "cdc",
)

SIZE_EDGES = (0, 150_000, 350_000, 1_000_000, 2_000_000, np.inf)
SIZE_LABELS = ("<=$150K", "$150K-$350K", "$350K-$1M", "$1M-$2M", ">$2M")
TERM_EDGES = (0, 84, 180, np.inf)
TERM_LABELS = ("<=7 years", "7-15 years", ">15 years")
GUAR_EDGES = (-0.01, 0.5, 0.75, 0.85, 1.01)
GUAR_LABELS = ("<=50%", "50-75%", "75-85%", ">85%")

NAICS_SECTORS = {
    "11": "Agriculture",
    "21": "Mining",
    "22": "Utilities",
    "23": "Construction",
    "31": "Manufacturing",
    "32": "Manufacturing",
    "33": "Manufacturing",
    "42": "Wholesale trade",
    "44": "Retail trade",
    "45": "Retail trade",
    "48": "Transportation",
    "49": "Transportation",
    "51": "Information",
    "52": "Finance and insurance",
    "53": "Real estate",
    "54": "Professional services",
    "55": "Management of companies",
    "56": "Administrative services",
    "61": "Education",
    "62": "Health care",
    "71": "Arts and recreation",
    "72": "Accommodation and food",
    "81": "Other services",
    "92": "Public administration",
}
REGIONS = {
    "Northeast": "CT ME MA NH RI VT NJ NY PA",
    "Midwest": "IL IN MI OH WI IA KS MN MO NE ND SD",
    "South": "DE FL GA MD NC SC VA DC WV AL KY MS TN AR LA OK TX PR VI",
    "West": "AZ CO ID MT NV NM UT WY AK CA HI OR WA GU",
}
STATE_REGION = {s: r for r, ss in REGIONS.items() for s in ss.split()}

# loan features known at approval (no outcome-derived column)
FEATURES = (
    "log_approval",
    "term_months",
    "guaranteed_share",
    "interest_rate",
    "variable_rate",
    "collateral_y",
    "revolver",
    "business_type",
    "sector",
    "business_age",
    "franchise",
    "processing_method",
    "region",
    "jobs",
)
CATEGORICAL = ("business_type", "sector", "business_age", "processing_method", "region")


# ------------------------------------------------------------------ policy
def load_policy(project_root: Path, expected_sha256: str | None = None) -> dict:
    p = Path(project_root) / POLICY_REL
    policy = json.loads(p.read_text(encoding="utf-8"))
    actual = bp1.criteria_hash(policy["criteria"])
    if actual != policy["criteria_sha256"]:
        raise RuntimeError(
            "bp5_policy.json criteria do not match their stored SHA-256 - edited after freezing. Re-run "
            "BP5_01."
        )
    if expected_sha256 and not actual.startswith(expected_sha256):
        raise RuntimeError(f"BP5 policy SHA-256 {actual[:16]} is not the expected {expected_sha256[:16]}.")
    return policy


# ------------------------------------------------------------------ files and columns
def norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def read_header(path: Path) -> tuple[list, str]:
    """First line of a CSV and the encoding that decodes it."""
    raw = Path(path).open("rb").read(1 << 16)
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    first = text.splitlines()[0] if text else ""
    return next(csv.reader(io.StringIO(first))), enc


def map_columns(header: list) -> dict:
    """canonical -> raw header; plus the lists of missing required / optional columns."""
    by_norm = {}
    for h in header:
        by_norm.setdefault(norm(h), h)
    mapping = {}
    for canon, alts in ALIASES.items():
        for a in alts:
            if a in by_norm:
                mapping[canon] = by_norm[a]
                break
    return {
        "mapping": mapping,
        "missing_required": [c for c in REQUIRED if c not in mapping],
        "missing_optional": [c for c in ALIASES if c not in mapping and c not in REQUIRED],
        "identifier_columns_skipped": [h for h in header if any(k in norm(h) for k in IDENTIFIER_HINTS)],
    }


def read_raw(
    path: Path, mapping: dict, threads: int | None = None, malformed: list | None = None
) -> tuple[pd.DataFrame, str]:
    """Read only the mapped columns (as text), renamed to canonical names. Identifiers are never read.
    Lines with the wrong number of fields are skipped and counted in `malformed` (one int appended per file).
    """
    import pyarrow as pa
    import pyarrow.csv as pacsv

    cols = list(dict.fromkeys(mapping.values()))
    if threads:
        pa.set_cpu_count(max(1, int(threads)))
    last = None
    for enc in ("utf8", "cp1252", "latin1"):
        bad = [0]

        def _skip(row, bad=bad):
            bad[0] += 1
            return "skip"

        try:
            tbl = pacsv.read_csv(
                str(path),
                read_options=pacsv.ReadOptions(encoding=enc, block_size=1 << 24, use_threads=True),
                parse_options=pacsv.ParseOptions(newlines_in_values=True, invalid_row_handler=_skip),
                convert_options=pacsv.ConvertOptions(
                    include_columns=cols,
                    column_types={c: pa.string() for c in cols},
                    strings_can_be_null=True,
                    quoted_strings_can_be_null=True,
                ),
            )
            df = tbl.to_pandas()
            inv = {}
            for canon, raw in mapping.items():
                inv.setdefault(raw, []).append(canon)
            out = pd.DataFrame({canon: df[raw] for raw, canons in inv.items() for canon in canons})
            if malformed is not None:
                malformed.append(int(bad[0]))
            return out, enc
        except (pa.ArrowInvalid, UnicodeDecodeError, LookupError) as e:  # wrong encoding -> try the next
            last = e
    raise RuntimeError(f"Could not read {Path(path).name}: {last}")


def parse_money(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s.astype("string").str.replace(r"[$,\s]", "", regex=True), errors="coerce").astype(
        "float64"
    )


DATE_FORMATS = (
    "%m/%d/%Y",
    "%Y-%m-%d",
    "%Y%m%d",
    "%m/%d/%Y %H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%m/%d/%y",
    "%d-%b-%y",
    "%d-%b-%Y",
)


def parse_dates(s: pd.Series) -> pd.Series:
    """Vectorised: pick the format that parses most of a sample, then parse; leftovers with a mixed parser."""
    t = s.astype("string").str.strip()
    t = t.mask(t.isin(["", "NaT", "nan", "None"]))
    nn = t.dropna()
    if nn.empty:
        return pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
    sample = nn.sample(min(len(nn), 5000), random_state=0)
    best = max(DATE_FORMATS, key=lambda f: pd.to_datetime(sample, format=f, errors="coerce").notna().mean())
    out = pd.to_datetime(t, format=best, errors="coerce")
    left = out.isna() & t.notna()
    if left.any():
        out[left] = pd.to_datetime(t[left], format="mixed", errors="coerce")
    return out.astype("datetime64[ns]")


def _flag(s: pd.Series, yes=("Y", "YES", "1", "TRUE", "T")) -> pd.Series:
    u = s.astype("string").str.strip().str.upper()
    return pd.Series(
        np.where(u.isin(yes), "Y", np.where(u.isin(("N", "NO", "0", "FALSE", "F")), "N", "Unknown")),
        index=s.index,
    )


def clean(raw: pd.DataFrame, as_of: pd.Timestamp) -> pd.DataFrame:
    """Typed loan table with derived fields (no rows removed here; see dq_flags)."""
    d = pd.DataFrame(index=raw.index)
    g = lambda c: raw[c] if c in raw.columns else pd.Series(pd.NA, index=raw.index, dtype="string")
    d["approval_fy"] = pd.to_numeric(g("approval_fy"), errors="coerce").astype("Int64")
    d["approval_date"] = parse_dates(g("approval_date"))
    d["first_disbursement_date"] = parse_dates(g("first_disbursement_date"))
    d["charge_off_date"] = parse_dates(g("charge_off_date"))
    d["paid_in_full_date"] = parse_dates(g("paid_in_full_date"))
    d["gross_approval"] = parse_money(g("gross_approval"))
    d["sba_guaranteed"] = parse_money(g("sba_guaranteed"))
    d["gross_charge_off"] = parse_money(g("gross_charge_off"))
    d["term_months"] = pd.to_numeric(g("term_months"), errors="coerce").astype("float64")
    rate = pd.to_numeric(
        g("interest_rate").astype("string").str.replace("%", "", regex=False), errors="coerce"
    ).astype("float64")
    if rate.notna().any() and rate.median() < 1.0:  # stored as a fraction -> percent
        rate = rate * 100.0
    d["interest_rate"] = rate
    d["variable_rate"] = (
        g("rate_type").astype("string").str.strip().str.upper().str[:1].eq("V").fillna(False).astype(np.int8)
    )
    # SBA writes paid in full as "P I F": compare without spaces
    d["loan_status"] = (
        g("loan_status")
        .astype("string")
        .str.replace(r"\s+", "", regex=True)
        .str.upper()
        .fillna("(BLANK)")
        .astype(str)
    )
    d["collateral"] = _flag(g("collateral"))
    d["collateral_y"] = (d.collateral == "Y").astype(np.int8)
    rv = g("revolver").astype("string").str.strip().str.upper()
    d["revolver"] = rv.isin(["1", "Y", "YES", "TRUE"]).fillna(False).astype(np.int8)
    bt = g("business_type").astype("string").str.strip().str.upper()
    d["business_type"] = (
        bt.where(bt.isin(["CORPORATION", "INDIVIDUAL", "PARTNERSHIP"]), "UNKNOWN")
        .fillna("UNKNOWN")
        .astype(str)
    )
    ba = g("business_age").astype("string").str.strip().str.lower()
    d["business_age"] = np.select(
        [
            ba.str.contains("startup|open business", na=False),
            ba.str.contains("new business|2 years or less", na=False),
            ba.str.contains("existing|more than 2", na=False),
            ba.str.contains("change of ownership", na=False),
        ],
        ["Startup", "New (<=2 years)", "Existing (>2 years)", "Change of ownership"],
        "Unknown",
    )
    naics = g("naics").astype("string").str.replace(r"\D", "", regex=True).str[:2]
    d["sector"] = naics.map(NAICS_SECTORS).fillna("Unknown").astype(str)
    st = g("project_state").astype("string").str.strip().str.upper()
    d["project_state"] = st.fillna("Unknown").astype(str)
    d["region"] = st.map(STATE_REGION).fillna("Unknown").astype(str)
    fc = g("franchise_code").astype("string").str.strip()
    d["franchise"] = (fc.notna() & ~fc.isin(["", "0", "00000", "nan"])).astype(np.int8)
    pm = g("processing_method").astype("string").str.strip().str.upper()
    top = pm.value_counts().head(12).index
    d["processing_method"] = pm.where(pm.isin(top), "OTHER").fillna("Unknown").astype(str)
    d["subprogram"] = g("subprogram").astype("string").str.strip().fillna("Unknown").astype(str)
    d["jobs"] = pd.to_numeric(g("jobs"), errors="coerce").astype("float64")
    d["sold_secondary"] = _flag(g("sold_secondary"))
    # derived
    with np.errstate(divide="ignore", invalid="ignore"):
        d["guaranteed_share"] = (d.sba_guaranteed / d.gross_approval.where(d.gross_approval > 0)).clip(0, 1)
        d["log_approval"] = np.log(d.gross_approval.where(d.gross_approval > 0))
    d["disbursed"] = d.loan_status.isin(DISBURSED).astype(np.int8)
    d["resolved"] = d.loan_status.isin(RESOLVED).astype(np.int8)
    d["default"] = (d.loan_status == "CHGOFF").astype(np.int8)
    d["charge_off_year"] = d.charge_off_date.dt.year.astype("Int64")
    d["months_approval_to_chargeoff"] = (d.charge_off_date - d.approval_date).dt.days / 30.4375
    d["chargeoff_within_5y"] = ((d["default"] == 1) & (d.months_approval_to_chargeoff <= 60)).astype(np.int8)
    d["seasoning_months_at_asof"] = (as_of - d.approval_date).dt.days / 30.4375
    d["size_band"] = pd.cut(d.gross_approval, SIZE_EDGES, labels=SIZE_LABELS, right=True).astype(str)
    d["term_band"] = (
        pd.cut(d.term_months, TERM_EDGES, labels=TERM_LABELS, right=True)
        .astype(str)
        .replace("nan", "Unknown")
    )
    d["guarantee_band"] = (
        pd.cut(d.guaranteed_share, GUAR_EDGES, labels=GUAR_LABELS).astype(str).replace("nan", "Unknown")
    )
    d["eval_segment"] = d.size_band + " | " + d.term_band
    return d


DQ_RULES = {
    "R1_approval_positive": "approved amount is a positive number",
    "R2_fiscal_year_valid": "approval fiscal year between 1991 and the file's as-of year",
    "R3_status_known": "loan status is one of PIF, CHGOFF, EXEMPT, COMMIT, CANCLD",
    "R4_chargeoff_complete": "a charged-off loan has a charge-off date and a positive charge-off amount",
    "R5_chargeoff_le_approval": "charge-off amount <= 105% of the approved amount (accrued interest "
    "allowance)",
    "R6_chargeoff_after_approval": "charge-off date on or after the approval date and not after the as-of "
    "date",
    "R7_pif_no_loss": "a paid-in-full loan has no charge-off amount",
    "R8_guarantee_valid": "SBA guaranteed amount between 0 and the approved amount",
    "R9_approval_date_present": "approval date present",
}


def dq_flags(d: pd.DataFrame, as_of) -> pd.DataFrame:
    """True = rule broken. A row breaking any rule is excluded from the certified data (and logged).
    as_of: one date, or one date per row (files can come from different SBA releases)."""
    co = d["default"] == 1
    f = pd.DataFrame(index=d.index)
    yr = (as_of.dt.year if isinstance(as_of, pd.Series) else pd.Series(as_of.year, index=d.index)).astype(
        float
    )
    f["R1_approval_positive"] = ~(d.gross_approval > 0)
    f["R2_fiscal_year_valid"] = ~(
        (d.approval_fy.astype(float) >= 1991) & (d.approval_fy.astype(float) <= yr + 1)
    )
    f["R3_status_known"] = ~d.loan_status.isin(list(STATUS))
    f["R4_chargeoff_complete"] = co & (d.charge_off_date.isna() | ~(d.gross_charge_off > 0))
    f["R5_chargeoff_le_approval"] = co & (d.gross_charge_off > 1.05 * d.gross_approval)
    f["R6_chargeoff_after_approval"] = (
        co & d.charge_off_date.notna() & ((d.charge_off_date < d.approval_date) | (d.charge_off_date > as_of))
    )
    f["R7_pif_no_loss"] = (d.loan_status == "PIF") & (d.gross_charge_off.fillna(0) > 0)
    f["R8_guarantee_valid"] = ~((d.sba_guaranteed >= 0) & (d.sba_guaranteed <= d.gross_approval * 1.0001))
    f["R9_approval_date_present"] = d.approval_date.isna()
    return f.fillna(False).astype(bool)


# ------------------------------------------------------------------ balance, EAD, LGD
def scheduled_balance(principal, annual_rate_pct, term_months, months_elapsed) -> np.ndarray:
    """Remaining balance of a level-payment (annuity) loan after k monthly payments; vectorised."""
    P = np.asarray(principal, float)
    n = np.maximum(np.asarray(term_months, float), 1.0)
    k = np.clip(np.asarray(months_elapsed, float), 0.0, n)
    r = np.nan_to_num(np.asarray(annual_rate_pct, float), nan=0.0) / 1200.0
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        g_n, g_k = np.power(1 + r, n), np.power(1 + r, k)
        bal = np.where(r > 1e-12, P * (g_n - g_k) / (g_n - 1), P * (1 - k / n))
    return np.clip(bal, 0.0, None)


def measure_losses(
    d: pd.DataFrame, workout_lag_months: float, rate_fill: float | None = None
) -> pd.DataFrame:
    """Loss measures for charged-off loans (NaN for the others).

    Primary (policy 1.1.0): EAD = approved amount (full commitment, 100% credit conversion factor) and
    LGD = loss / approved amount - no assumption, and EAD x LGD returns the actual dollar loss exactly.
    Upper bound (sensitivity): EAD = scheduled level-payment balance at (charge-off date - workout lag),
    floored at
    the loss, and LGD = loss / that balance. On SBA 7(a) it is biased up because SBA charges loans off years
    after
    default (often after the scheduled maturity), so it is reported, not used.
    """
    out = pd.DataFrame(index=d.index)
    co = (d["default"] == 1).to_numpy()
    appr = d.gross_approval.to_numpy(float)
    loss = d.gross_charge_off.to_numpy(float)
    start = d.first_disbursement_date.fillna(d.approval_date)
    mob_co = (d.charge_off_date - start).dt.days.to_numpy(dtype=float) / 30.4375
    mob_def = np.clip(mob_co - workout_lag_months, 0, None)
    term = d.term_months.to_numpy(float)
    term_ok = np.isfinite(term) & (term > 0)
    rate = d.interest_rate.to_numpy(float)
    if rate_fill is not None:
        rate = np.where(np.isfinite(rate), rate, rate_fill)
    bal = scheduled_balance(appr, rate, term, mob_def)
    sched = np.where((d.revolver.to_numpy() == 1) | ~term_ok, appr, bal)
    ead_am = np.fmax(sched, np.nan_to_num(loss, nan=0.0))
    with np.errstate(divide="ignore", invalid="ignore"):
        loa = np.where(appr > 0, loss / appr, np.nan)
        lgd_am = np.where(ead_am > 0, loss / ead_am, np.nan)
    out["months_on_book_at_chargeoff"] = np.where(co, mob_co, np.nan)
    out["charged_off_after_maturity"] = (co & term_ok & (mob_co >= term)).astype(np.int8)
    out["ead_est"] = np.where(co, appr, np.nan)
    out["lgd_est"] = np.where(co, np.clip(loa, 0, 1), np.nan)
    out["lgd_capped"] = (co & (loa > 1)).astype(np.int8)
    out["loss_on_approval"] = np.where(co, loa, np.nan)
    out["ead_amortised"] = np.where(co, ead_am, np.nan)
    out["lgd_amortised"] = np.where(co, np.clip(lgd_am, 0, 1), np.nan)
    out["amortised_floor_binds"] = (co & (sched < loss)).astype(np.int8)
    out["lender_loss"] = np.where(co, loss * (1 - d.guaranteed_share.to_numpy(float)), np.nan)
    return out


def segment_table(d: pd.DataFrame, by, value="lgd_est", min_n: int = 1) -> pd.DataFrame:
    """Default-weighted (one weight per charged-off loan) mean of a loss measure by segment."""
    m = d[d["default"] == 1]
    t = (
        m.groupby(by, observed=True)
        .agg(
            charge_offs=(value, "size"),
            mean=(value, "mean"),
            median=(value, "median"),
            loss_usd=("gross_charge_off", "sum"),
        )
        .reset_index()
    )
    return t[t.charge_offs >= min_n].reset_index(drop=True)


def cumulative_chargeoff_rate(d: pd.DataFrame, by) -> pd.DataFrame:
    """Share of disbursed loans charged off within 60 months of approval, by group."""
    m = d[d.disbursed == 1]
    t = (
        m.groupby(by, observed=True)
        .agg(loans=("chargeoff_within_5y", "size"), charged_off_5y=("chargeoff_within_5y", "sum"))
        .reset_index()
    )
    t["cdr5_pct"] = 100 * t.charged_off_5y / t.loans
    return t


def psi(expected: np.ndarray, actual: np.ndarray, eps: float = 1e-4) -> float:
    e = np.clip(np.asarray(expected, float), eps, None)
    a = np.clip(np.asarray(actual, float), eps, None)
    e, a = e / e.sum(), a / a.sum()
    return float(np.sum((a - e) * np.log(a / e)))


# ------------------------------------------------------------------ fingerprints and the locked test split
def frame_fingerprint(df: pd.DataFrame) -> str:
    """Content fingerprint of a table: independent of file timestamps and compression."""
    h = hashlib.sha256("|".join(map(str, df.columns)).encode())
    h.update(pd.util.hash_pandas_object(df.reset_index(drop=True), index=False).to_numpy().tobytes())
    return h.hexdigest()


def sha256_file(p: Path, chunk: int = 16 << 20) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(chunk), b""):
            h.update(b)
    return h.hexdigest()


def open_test(
    project_root: Path,
    notebook: str,
    policy_sha256: str,
    champion: str = "",
    model_fingerprint: str = "",
    content_fingerprint: str = "",
    columns=None,
) -> pd.DataFrame:
    """The only sanctioned way to read the BP5 test split: every opening is logged."""
    root = Path(project_root)
    df = pd.read_parquet(root / CERT_REL / SPLIT_FILES["test"], columns=columns)
    log = root / ACCESS_LOG_REL
    row = {
        "utc": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"),
        "notebook": notebook,
        "policy_sha256": policy_sha256[:16],
        "champion": champion,
        "model_fingerprint": model_fingerprint,
        "rows": len(df),
        "content_fingerprint": content_fingerprint,
        "scores_fingerprint": "",
    }
    pd.DataFrame([row]).to_csv(log, mode="a", header=not log.exists(), index=False)
    return df


# ----------------------------------------------------- LGD models (BP5_02 fits, BP5_03 and the service score)
NUMERIC = (
    "log_approval",
    "term_months",
    "guaranteed_share",
    "interest_rate",
    "variable_rate",
    "collateral_y",
    "revolver",
    "franchise",
    "log_jobs",
)
CANDIDATE_NAMES = ("segment_table", "fractional_logit", "lightgbm")
SEGMENT_KEYS = ("size_band", "term_band", "collateral", "revolver")
CREDIBILITY_K = 50.0
LGBM_PARAMS = {
    "objective": "cross_entropy",
    "learning_rate": 0.05,
    "num_leaves": 31,
    "min_child_samples": 200,
    "subsample": 0.8,
    "subsample_freq": 1,
    "colsample_bytree": 0.8,
    "reg_lambda": 1.0,
    "n_estimators": 300,
    "deterministic": True,
    "force_row_wise": True,
    "seed": 42,
    "verbose": -1,
}
ROUND = 10  # stored floats rounded so a rebuild is byte-identical despite floating-point noise


def feature_frame(d: pd.DataFrame) -> pd.DataFrame:
    """Loan features known at approval (no outcome-derived column)."""
    X = pd.DataFrame(index=d.index)
    for c in NUMERIC:
        if c == "log_jobs":
            X[c] = np.log1p(pd.to_numeric(d["jobs"], errors="coerce").clip(lower=0)).astype(float)
        else:
            X[c] = pd.to_numeric(d[c], errors="coerce").astype(float)
    for c in CATEGORICAL:
        X[c] = d[c].astype(str)
    return X


def _r(x):
    return float(round(float(x), ROUND))


def _segment_key(d: pd.DataFrame) -> pd.Series:
    return d[list(SEGMENT_KEYS)].astype(str).agg(" | ".join, axis=1)


def fit_candidate(name: str, d: pd.DataFrame, y: np.ndarray, threads: int = 1) -> dict:
    """Fit one candidate on charged-off loans d with LGD y in [0, 1]; returns a JSON-safe model dict."""
    y = np.clip(np.asarray(y, float), 0, 1)
    base = {"type": name, "n_train": int(len(y)), "train_mean": _r(y.mean())}
    if name == "segment_table":
        key, size = _segment_key(d), d["size_band"].astype(str)
        port = y.mean()
        sz = pd.DataFrame({"s": size.to_numpy(), "y": y}).groupby("s").y.agg(["size", "mean"])
        sz_shrunk = {
            s: _r((r["size"] * r["mean"] + CREDIBILITY_K * port) / (r["size"] + CREDIBILITY_K))
            for s, r in sz.iterrows()
        }
        g = (
            pd.DataFrame({"k": key.to_numpy(), "s": size.to_numpy(), "y": y})
            .groupby(["k", "s"])
            .y.agg(["size", "mean"])
            .reset_index()
        )
        g["w"] = g["size"] / (g["size"] + CREDIBILITY_K)
        g["pred"] = g.w * g["mean"] + (1 - g.w) * g.s.map(sz_shrunk)
        return {
            **base,
            "portfolio": _r(port),
            "size_band": sz_shrunk,
            "segments": {k: _r(v) for k, v in zip(g.k, g.pred)},
            "segment_n": {k: int(v) for k, v in zip(g.k, g["size"])},
        }
    X = feature_frame(d)
    if name == "fractional_logit":
        import statsmodels.api as sm

        med = {c: _r(X[c].median()) if X[c].notna().any() else 0.0 for c in NUMERIC}
        Xn = X[list(NUMERIC)].fillna(med)
        mu = {c: _r(Xn[c].mean()) for c in NUMERIC}
        sd = {c: _r(Xn[c].std()) if Xn[c].std() > 0 else 1.0 for c in NUMERIC}
        levels = {}
        for c in CATEGORICAL:
            vc = X[c].value_counts()
            levels[c] = sorted(vc[vc >= 200].index.tolist())
        spec = {"median": med, "mean": mu, "sd": sd, "levels": levels}
        M = _glm_matrix(X, spec)
        res = sm.GLM(y, M, family=sm.families.Binomial()).fit(maxiter=100, tol=1e-10)
        return {
            **base,
            "spec": spec,
            "columns": list(M.columns),
            "coef": [_r(c) for c in res.params],
            "converged": bool(res.converged),
            "deviance": _r(res.deviance),
        }
    if name == "lightgbm":
        import lightgbm as lgb

        levels = {c: sorted(X[c].unique().tolist()) for c in CATEGORICAL}
        A = _lgbm_matrix(X, levels)
        params = {**LGBM_PARAMS, "num_threads": int(threads)}
        n_est = params.pop("n_estimators")
        booster = lgb.train(
            params,
            lgb.Dataset(A, label=y, categorical_feature=list(CATEGORICAL), free_raw_data=False),
            num_boost_round=n_est,
        )
        imp = dict(zip(A.columns, booster.feature_importance("gain").round(4).tolist()))
        return {
            **base,
            "levels": levels,
            "columns": list(A.columns),
            "booster": booster.model_to_string(),
            "importance_gain": {k: float(v) for k, v in imp.items()},
        }
    raise ValueError(name)


def _glm_matrix(X: pd.DataFrame, spec: dict) -> pd.DataFrame:
    M = pd.DataFrame(index=X.index)
    M["const"] = 1.0
    for c in NUMERIC:
        M[c] = (X[c].fillna(spec["median"][c]) - spec["mean"][c]) / spec["sd"][c]
    for c in CATEGORICAL:
        for lv in spec["levels"][c][1:]:  # first level is the reference
            M[f"{c}={lv}"] = (X[c] == lv).astype(float)
    return M


def _lgbm_matrix(X: pd.DataFrame, levels: dict) -> pd.DataFrame:
    A = X[list(NUMERIC)].copy()
    for c in CATEGORICAL:
        codes = pd.Categorical(X[c], categories=levels[c]).codes.astype(float)
        A[c] = np.where(codes < 0, np.nan, codes)
    return A


_BOOSTERS = {}


def predict(model: dict, d: pd.DataFrame, threads: int | None = None) -> np.ndarray:
    """Long-run LGD in [0, 1] for each loan. threads: LightGBM prediction threads (1 is fastest for a single
    loan;
    the result is identical for any thread count)."""
    t = model["type"]
    if t == "segment_table":
        key, size = _segment_key(d), d["size_band"].astype(str)
        p = key.map(model["segments"])
        p = p.fillna(size.map(model["size_band"])).fillna(model["portfolio"])
        return np.clip(p.to_numpy(float), 0, 1)
    X = feature_frame(d)
    if t == "fractional_logit":
        M = _glm_matrix(X, model["spec"]).reindex(columns=model["columns"], fill_value=0.0)
        z = M.to_numpy(float) @ np.asarray(model["coef"], float)
        return 1.0 / (1.0 + np.exp(-z))
    if t == "lightgbm":
        import lightgbm as lgb

        k = hashlib.sha256(model["booster"].encode()).hexdigest()
        if k not in _BOOSTERS:
            _BOOSTERS[k] = lgb.Booster(model_str=model["booster"])
        A = _lgbm_matrix(X, model["levels"])[model["columns"]]
        return np.clip(_BOOSTERS[k].predict(A, **({"num_threads": int(threads)} if threads else {})), 0, 1)
    raise ValueError(t)


def downturn_lgd(model: dict, d: pd.DataFrame, long_run: np.ndarray | None = None) -> np.ndarray:
    """Long-run LGD plus the evaluation-segment downturn add-on (>= 0), capped at 1."""
    lr = predict(model, d) if long_run is None else np.asarray(long_run, float)
    seg = d["size_band"].astype(str) + " | " + d["term_band"].astype(str)
    add = (
        seg.map(model["downturn_addon"]["segments"])
        .fillna(model["downturn_addon"]["portfolio"])
        .to_numpy(float)
    )
    return np.clip(lr + add, 0, 1)


def content_fingerprint(model: dict) -> str:
    """SHA-256 of the model content: ignores creation time and LightGBM's thread-count line."""
    m = {k: v for k, v in model.items() if k not in ("created_utc", "content_sha256", "fit_seconds")}
    s = json.dumps(m, sort_keys=True, default=str)
    s = re.sub(r"\[num_threads: \d+\]", "", s)
    return hashlib.sha256(s.encode()).hexdigest()


def load_model(project_root: Path) -> dict:
    m = json.loads((Path(project_root) / MODEL_REL).read_text(encoding="utf-8"))
    if content_fingerprint(m) != m.get("content_sha256"):
        raise RuntimeError(
            "lgd_model.json content does not match its stored fingerprint - edited after BP5_02."
        )
    return m


# ------------------------------------------------------------------ service inputs and reason codes
REQUEST_FIELDS = (
    "gross_approval",
    "term_months",
    "guaranteed_share",
    "interest_rate",
    "variable_rate",
    "collateral",
    "revolver",
    "franchise",
    "jobs",
    "business_type",
    "sector",
    "business_age",
    "processing_method",
    "region",
)


def loan_frame(records: list) -> pd.DataFrame:
    """Loans as the service receives them (one dict per loan) -> the columns the model and the downturn
    add-on use.
    """
    d = pd.DataFrame.from_records(records)
    for c in ("gross_approval", "term_months", "guaranteed_share", "interest_rate", "jobs"):
        d[c] = pd.to_numeric(d.get(c), errors="coerce").astype(float)
    for c in ("variable_rate", "revolver", "franchise"):
        d[c] = pd.to_numeric(d.get(c), errors="coerce").fillna(0).astype(np.int8)
    d["collateral"] = d.get("collateral", "Unknown").fillna("Unknown").astype(str)
    d["collateral_y"] = (d.collateral == "Y").astype(np.int8)
    for c, dflt in (
        ("business_type", "UNKNOWN"),
        ("sector", "Unknown"),
        ("business_age", "Unknown"),
        ("processing_method", "Unknown"),
        ("region", "Unknown"),
    ):
        d[c] = d.get(c, dflt).fillna(dflt).astype(str)
    with np.errstate(divide="ignore", invalid="ignore"):
        d["log_approval"] = np.log(d.gross_approval.where(d.gross_approval > 0))
    d["size_band"] = pd.cut(d.gross_approval, SIZE_EDGES, labels=SIZE_LABELS, right=True).astype(str)
    d["term_band"] = (
        pd.cut(d.term_months, TERM_EDGES, labels=TERM_LABELS, right=True)
        .astype(str)
        .replace("nan", "Unknown")
    )
    return d


def reason_codes(model: dict, d: pd.DataFrame, k: int = 3, threads: int | None = None) -> list:
    """Top k features pushing each loan's LGD up (LightGBM: tree contributions; logit: coefficient x
    value).
    """
    if model["type"] == "lightgbm":
        import lightgbm as lgb

        h = hashlib.sha256(model["booster"].encode()).hexdigest()
        if h not in _BOOSTERS:
            _BOOSTERS[h] = lgb.Booster(model_str=model["booster"])
        A = _lgbm_matrix(feature_frame(d), model["levels"])[model["columns"]]
        C = _BOOSTERS[h].predict(A, pred_contrib=True, **({"num_threads": int(threads)} if threads else {}))[
            :, :-1
        ]
        names = model["columns"]
    elif model["type"] == "fractional_logit":
        M = _glm_matrix(feature_frame(d), model["spec"]).reindex(columns=model["columns"], fill_value=0.0)
        C = M.to_numpy(float)[:, 1:] * np.asarray(model["coef"], float)[1:]
        names = model["columns"][1:]
    else:
        return [["segment " + s] for s in _segment_key(d)]
    order = np.argsort(-C, axis=1)[:, :k]
    return [[names[j] for j in row if C[i, j] > 0] for i, row in enumerate(order)]
