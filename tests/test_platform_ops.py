"""Tests for the operations layer: pipeline order (Prefect flow), model-registry summaries (MLflow) and the
AI-agent tool server (MCP). None of these tests needs the real data, a running service or MLflow/Prefect
installed.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


flow = _load("ccr_pipeline_flow", "orchestration/pipeline_flow.py")
reg = _load("ccr_register_models", "mlops/register_models.py")


def test_pipeline_order_respects_dependencies():
    ids = [s[0] for s in flow.plan()]
    assert len(ids) == len(set(ids)) == 34
    pos = {s: i for i, s in enumerate(ids)}
    assert ids[0] == "00_platform" and ids[-1] == "rollup"
    for bp in ("BP1", "BP2", "BP3", "BP4", "BP5", "BP6"):
        assert [pos[f"{bp}_0{k}"] for k in range(1, 6)] == sorted(pos[f"{bp}_0{k}"] for k in range(1, 6))
    assert pos["BP2_02"] > pos["BP1_04"]  # the master scale needs the BP1 PD model
    for bp in ("BP1", "BP2", "BP3", "BP4"):  # the executive reports publish the real-loan LGD from BP5
        assert pos[f"{bp}_05"] > pos["BP5_05"]
    assert pos["BP6_01"] > pos["BP5_05"] and pos["BP6_01"] > pos["BP2_04"]


def test_pipeline_notebooks_exist_and_select():
    missing = [str(p) for _, p, _ in flow.plan() if not p.exists()]
    assert not missing, missing
    assert [s[0] for s in flow.select(flow.plan(), None, "BP6")] == [f"BP6_0{k}" for k in range(1, 6)]
    assert flow.select(flow.plan(), "BP6_04", None)[0][0] == "BP6_04"
    with pytest.raises(SystemExit):
        flow.select(flow.plan(), "BP9_01", None)


def test_registry_summary_from_feed():
    feed = {
        "model_id": "CCR-BP5-LGD-001",
        "verdict": "BP5 COMPLETE - VALIDATED AND PACKAGED",
        "validated": True,
        "champion": "lightgbm",
        "criteria_met": "10 of 10",
        "central_lgd": 0.5578,
    }
    s = reg.summarise("BP5", feed)
    assert s["metrics"]["criteria_met"] == 10 and s["metrics"]["criteria_total"] == 10
    assert s["validated"] is True and s["params"]["model_id"] == "CCR-BP5-LGD-001"
    cond = reg.summarise(
        "BP3", {"verdict": "ACCEPTED WITH CONDITIONS", "validated": False, "criteria_met": "13 of 14"}
    )
    assert cond["validated"] is False
    assert set(reg.MODELS) == {"BP1", "BP2", "BP3", "BP4", "BP5", "BP6"}


mcp_mod = pytest.importorskip("mcp")


@pytest.fixture()
def agent(tmp_path, monkeypatch):
    feeds = tmp_path / "99_Executive_Rollup" / "artifacts"
    feeds.mkdir(parents=True)
    (feeds / "99_Executive_Rollup_summary.json").write_text(
        json.dumps(
            {
                "generated_at_utc": "2026-12-27T00:00:00+00:00",
                "criteria_met": "66 of 73",
                "open_findings": 10,
                "scorecard": [{"bp": "BP1", "criteria": "14 of 14"}],
                "kpis": [{"label": "Business problems delivered", "value": "6 of 6"}],
            }
        ),
        encoding="utf-8",
    )
    (feeds / "BP5_rollup.json").write_text(
        json.dumps({"bp": "BP5", "model_id": "CCR-BP5-LGD-001", "secret_internal": "x"}), encoding="utf-8"
    )
    monkeypatch.setenv("CCR_ROOT", str(tmp_path))
    monkeypatch.setenv("CCR_BP1_URL", "http://127.0.0.1:9")  # nothing listens on the discard port
    return _load("ccr_mcp_server", "agents/mcp_server.py")


def test_agent_tools_are_read_only(agent):
    tools = agent.mcp._tool_manager.list_tools()
    names = {t.name for t in tools}
    assert {"portfolio_scorecard", "score_probability_of_default", "capital_requirement"} <= names
    assert all(t.annotations and t.annotations.read_only_hint for t in tools)
    assert not any(w in n for n in names for w in ("approve", "write", "update", "delete"))


def test_agent_reads_feeds_and_reports_unreachable_service(agent):
    assert agent.portfolio_scorecard()["criteria_met"] == "66 of 73"
    assert agent.portfolio_kpis()[0]["value"] == "6 of 6"
    card = agent.model_card("BP5")
    assert card["model_id"] == "CCR-BP5-LGD-001" and "secret_internal" not in card
    out = agent.score_probability_of_default("T1", {"roa": 0.1})
    assert "unreachable" in out["error"]


site = _load("ccr_build_site", "scripts/build_site.py")


@pytest.mark.skipif(
    not (ROOT / "99_Executive_Rollup" / "artifacts" / "99_Executive_Rollup_summary.json").exists(),
    reason="rollup feeds not built",
)
def test_readme_results_match_the_rollup_feed():
    """Same truth: the README results block must be exactly what the rollup feed says."""
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    i, j = text.index(site.START), text.index(site.END) + len(site.END)
    assert text[i:j] == site.readme_block(), "run: python scripts/build_site.py --update-readme"
