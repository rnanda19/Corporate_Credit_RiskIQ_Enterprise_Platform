"""Model Context Protocol (MCP) server: lets AI agents (Claude, Copilot agents, internal LLM assistants) use
the Corporate Credit Risk IQ platform through governed tools.

Design - the agent never touches a model file. Every scoring tool is a typed call to the deployed,
authenticated FastAPI services (API key, Prometheus metrics, input validation, batch limits), so an agent's
request is metered, logged and checked exactly like any other client. Read-only tools serve the validated
portfolio results from the executive-rollup feeds. No tool writes, approves or changes a model, a threshold or
a governance decision.

    pip install "mcp>=2.4,<3" httpx
    python agents/mcp_server.py                       # stdio transport (Claude Desktop, Claude Code, IDE
    agents)
    python agents/mcp_server.py --http --port 8010    # streamable HTTP transport at http://127.0.0.1:8010/mcp

Environment: CCR_API_KEY (sent as X-API-Key), CCR_BP1_URL ... CCR_BP6_URL (defaults: the docker-compose
ports).
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any, Literal

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

ROOT = Path(os.environ.get("CCR_ROOT", Path(__file__).resolve().parents[1]))
FEEDS = ROOT / "99_Executive_Rollup" / "artifacts"
URLS = {
    "bp1": os.environ.get("CCR_BP1_URL", "http://127.0.0.1:8000"),
    "bp2": os.environ.get("CCR_BP2_URL", "http://127.0.0.1:8001"),
    "bp4": os.environ.get("CCR_BP4_URL", "http://127.0.0.1:8004"),
    "bp5": os.environ.get("CCR_BP5_URL", "http://127.0.0.1:8005"),
    "bp6": os.environ.get("CCR_BP6_URL", "http://127.0.0.1:8006"),
}
TIMEOUT = float(os.environ.get("CCR_MCP_TIMEOUT", "10"))
# every tool only reads or scores: nothing is written, approved or changed
READ_ONLY = ToolAnnotations(
    read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)

mcp = MCPServer(
    "corporate-credit-riskiq",
    title="Corporate Credit Risk IQ",
    version="1.0.0",
    instructions=(
        "Corporate credit-risk tools for a bank's credit, risk and finance teams. "
        "Scores come from validated or conditionally accepted models; every result carries "
        "its model id and governance status - report them. BP1-BP6 are research-grade "
        "portfolio models on public data (US bankruptcy filings and SBA 7(a) loans), not a "
        "bank's approved production models: never present a result as a credit decision."
    ),
)


def _call(svc: str, method: str, path: str, body: dict | None = None) -> dict:
    headers = {"X-API-Key": os.environ.get("CCR_API_KEY", "")}
    try:
        r = httpx.request(method, URLS[svc] + path, json=body, headers=headers, timeout=TIMEOUT)
    except httpx.HTTPError as e:
        why = type(e).__name__
        return {"error": f"{svc} service unreachable at {URLS[svc]} ({why}) - start it with docker compose"}
    if r.status_code != 200:
        return {"error": f"{svc} service returned HTTP {r.status_code}", "detail": r.text[:500]}
    return r.json()


def _feed(name: str) -> dict:
    p = FEEDS / name
    if not p.exists():
        raise FileNotFoundError(f"{p.name} not found - run the executive rollup notebook first")
    return json.loads(p.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- read-only portfolio tools


@mcp.tool(annotations=READ_ONLY)
def portfolio_scorecard() -> dict:
    """Model-risk scorecard of all six models: validation status, frozen criteria met, open findings and key
    result."""
    s = _feed("99_Executive_Rollup_summary.json")
    return {
        "generated_at_utc": s.get("generated_at_utc"),
        "criteria_met": s.get("criteria_met"),
        "open_findings": s.get("open_findings"),
        "models": s.get("scorecard", []),
    }


@mcp.tool(annotations=READ_ONLY)
def portfolio_kpis() -> list:
    """Headline portfolio KPIs from the executive rollup (value, target and status for each)."""
    return _feed("99_Executive_Rollup_summary.json").get("kpis", [])


@mcp.tool(annotations=READ_ONLY)
def model_card(bp: Literal["BP1", "BP2", "BP3", "BP4", "BP5", "BP6"]) -> dict:
    """Governance facts for one business problem: model id, verdict, champion, policy version and hash,
    criteria met, open findings and recommendations."""
    f = _feed(f"{bp}_rollup.json")
    keep = (
        "bp",
        "title",
        "model_id",
        "verdict",
        "validated",
        "champion",
        "criteria_met",
        "policy_version",
        "policy_sha256",
        "generated_at_utc",
        "open_findings",
        "recommendations",
        "governance_decision",
    )
    return {k: f[k] for k in keep if k in f}


# ---------------------------------------------------------------- scoring tools (call the governed services)


@mcp.tool(annotations=READ_ONLY)
def bp1_required_features() -> dict:
    """List the financial-ratio features the BP1 probability-of-default model needs."""
    return _call("bp1", "GET", "/features")


@mcp.tool(annotations=READ_ONLY)
def score_probability_of_default(obligor_id: str, features: dict[str, float | None]) -> dict:
    """BP1 - one-year probability of default (PD) for a corporate obligor from its financial ratios. Call
    bp1_required_features first; missing ratios may be null."""
    return _call("bp1", "POST", "/score", {"obligor_id": obligor_id, "features": features})


@mcp.tool(annotations=READ_ONLY)
def rate_probability(obligor_id: str, pd: float) -> dict:
    """BP2 - map a probability of default (0-1) to its master-scale rating grade (G1 best ... G10)."""
    return _call("bp2", "POST", "/rate/pd", {"obligor_id": obligor_id, "pd": pd})


@mcp.tool(annotations=READ_ONLY)
def early_warning_alert(
    obligor_id: str,
    pd: float,
    grade: int,
    ratios: dict[str, float | None],
    pd_prev: float | None = None,
    grade_prev: int | None = None,
) -> dict:
    """BP4 - early-warning check: does this obligor trigger a watch-list alert, and which signals fired?"""
    body: dict[str, Any] = {"obligor_id": obligor_id, "pd": pd, "grade": grade, "ratios": ratios}
    body.update({k: v for k, v in (("pd_prev", pd_prev), ("grade_prev", grade_prev)) if v is not None})
    return _call("bp4", "POST", "/alert", body)


@mcp.tool(annotations=READ_ONLY)
def estimate_loss_given_default(
    loan_id: str,
    gross_approval: float,
    guaranteed_share: float,
    term_months: float | None = None,
    interest_rate: float | None = None,
    collateral: Literal["Y", "N", "Unknown"] = "Unknown",
    jobs: float | None = None,
    sector: str = "Unknown",
) -> dict:
    """BP5 - loss given default (long-run and downturn) for a small-business loan, from the real-loan SBA 7(a)
    model. gross_approval in US dollars; guaranteed_share 0-1; interest_rate in percent."""
    body: dict[str, Any] = {
        "loan_id": loan_id,
        "gross_approval": gross_approval,
        "guaranteed_share": guaranteed_share,
        "collateral": collateral,
        "sector": sector,
    }
    body.update(
        {
            k: v
            for k, v in (("term_months", term_months), ("interest_rate", interest_rate), ("jobs", jobs))
            if v is not None
        }
    )
    return _call("bp5", "POST", "/lgd", body)


@mcp.tool(annotations=READ_ONLY)
def capital_requirement(
    obligor_id: str,
    ead: float,
    grade: str | None = None,
    lgd: float | None = None,
    maturity: float | None = None,
    approach: Literal["airb", "firb"] = "airb",
) -> dict:
    """BP6 - Basel internal-ratings-based (IRB) risk-weighted assets and capital for one exposure, with the
    stress scenarios. ead (exposure at default) in US dollars; grade like "G5"."""
    body: dict[str, Any] = {"obligor_id": obligor_id, "ead": ead, "approach": approach}
    body.update({k: v for k, v in (("grade", grade), ("lgd", lgd), ("maturity", maturity)) if v is not None})
    return _call("bp6", "POST", "/capital", body)


@mcp.tool(annotations=READ_ONLY)
def services_health() -> dict:
    """Health of every scoring service (model loaded, version, policy hash)."""
    return {svc: _call(svc, "GET", "/health") for svc in URLS}


@mcp.resource("ccr://scorecard")
def scorecard_resource() -> str:
    """The executive-rollup scorecard as JSON."""
    return json.dumps(portfolio_scorecard(), indent=2)


@mcp.prompt()
def credit_committee_brief(obligor_id: str) -> str:
    """Prompt template: assemble a credit-committee brief for one obligor using the tools."""
    return (
        f"Prepare a one-page credit-committee brief for obligor {obligor_id}. "
        "Use score_probability_of_default, rate_probability, early_warning_alert and "
        "capital_requirement. Quote each model id and its governance status from model_card, "
        "state any open findings that apply, and end with the decision the committee must take "
        "- do not take it yourself."
    )


def main() -> None:
    ap = argparse.ArgumentParser(description="Corporate Credit Risk IQ MCP server")
    ap.add_argument("--http", action="store_true", help="serve streamable HTTP instead of stdio")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8010)
    a = ap.parse_args()
    if a.http:
        mcp.run(transport="streamable-http", host=a.host, port=a.port)
    else:
        mcp.run()


if __name__ == "__main__":
    main()
