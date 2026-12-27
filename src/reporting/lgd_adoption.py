"""Adopted real-loan LGD (loss given default) for the BP1-BP4 executive reports.

Decision LGD-ADOPT-2026-12-27, approved by the project owner on 2026-12-27: the LGD-driven loss, provision
and value figures of
BP1-BP4 are published at the real-loan LGD measured in BP5 (SBA 7(a) loans over $1M, long-run, central).
Development and
validation of BP1-BP4 ran at the 40% assumption; no model, PD, grade, stage, alert or frozen criterion
depends on LGD, so the
criteria results do not change. Expected loss, ECL and loss figures are linear in LGD and are re-computed
exactly.

Not changed: foundation-IRB capital and risk-based pricing capital in BP1 and BP2 keep the supervisory 40%
LGD, because the
foundation approach prescribes it (Basel CRE32: senior unsecured claims on non-financial corporates). Capital
at the bank's own
(downturn) real-loan LGD is the advanced-IRB figure in BP6.
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

DECISION = {
    "decision_id": "LGD-ADOPT-2026-12-27",
    "approved_by": "Project owner",
    "approved_on": "2026-12-27",
    "scope": "LGD-driven loss, provision and value figures of BP1-BP4 (not foundation-IRB capital, which "
    "keeps the supervisory 40%)",
}


def load(project_root: Path, dev_lgd: float) -> dict:
    """The adopted LGD from the BP5 rollup feed. Raises if BP5 has not been run (the adoption needs its
    evidence).
    """
    p = Path(project_root) / "99_Executive_Rollup" / "artifacts" / "BP5_rollup.json"
    if not p.exists():
        raise RuntimeError(
            "BP5 rollup feed missing - run BP5_04 and BP5_05 first: the adopted LGD comes from BP5."
        )
    r5 = json.loads(p.read_text(encoding="utf-8"))
    central = float(r5["central_lgd"])
    scn = r5.get("lgd_scenarios", [])
    downturn = next(
        (float(s["lgd"]) for s in scn if "over" in s["scenario"] and "downturn" in s["scenario"]),
        float("nan"),
    )
    if not (0.0 < central < 1.0):
        raise RuntimeError(f"BP5 central LGD {central} is not a valid LGD.")
    return {
        **DECISION,
        "lgd": central,
        "lgd_downturn": downturn,
        "dev_lgd": float(dev_lgd),
        "factor": central / float(dev_lgd),
        "source": "BP5 real-loan LGD: SBA 7(a) loans over $1M, long-run central estimate (data.sba.gov, "
        "public domain)",
        "bp5_content_sha256": r5.get("content_sha256", ""),
        "bp5_policy_sha256": r5.get("policy_sha256", ""),
    }


def log(project_root: Path, bp: str, adopted: dict) -> bool:
    """Record the adoption once per business problem in governance/policy_change_log.csv. Returns True if a
    row was added.
    """
    f = Path(project_root) / "governance" / "policy_change_log.csv"
    key = f"{adopted['decision_id']} {bp}"
    rows = list(csv.reader(f.open(encoding="utf-8"))) if f.exists() else []
    if any(key in (r[-1] if r else "") for r in rows):
        return False
    new = not rows
    with f.open("a", encoding="utf-8", newline="") as h:
        w = csv.writer(h)
        if new:
            w.writerow(
                [
                    "utc",
                    "policy",
                    "old_version",
                    "new_version",
                    "old_sha256",
                    "new_sha256",
                    "thresholds_changed",
                    "reason",
                ]
            )
        w.writerow(
            [
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
                f"{bp} report LGD",
                f"{adopted['dev_lgd']:.4f}",
                f"{adopted['lgd']:.4f}",
                "",
                adopted.get("bp5_content_sha256", ""),
                False,
                f"{key}: LGD-driven figures of the {bp} executive report published at the BP5 real-loan LGD "
                f"{adopted['lgd']:.1%} "
                f"(was {adopted['dev_lgd']:.0%}); factor x{adopted['factor']:.4f}, exact because the figures "
                f"are linear in LGD. "
                f"Frozen policy, model and criteria unchanged; foundation-IRB capital keeps the supervisory "
                f"40%. "
                f"Approved by the project owner on {adopted['approved_on']}.",
            ]
        )
    return True
