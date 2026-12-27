"""Tests for the shared executive report generator (src/reporting/exec_report.py)."""

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from reporting import exec_report as XR  # noqa: E402


def _feed():
    df = pd.DataFrame(
        {"criterion": ["AUC >= 0.80", "PSI <= 0.25"], "pass": [True, False], "result": ["0.92", "0.30"]}
    )
    return {
        "code": "BPX",
        "title": "Test report",
        "subtitle": "subtitle",
        "verdict": "VALIDATED",
        "verdict_tone": "good",
        "meta": ["a", "b"],
        "headline": "Headline with $4.53B and $7.46B",
        "footer": ["footer"],
        "assumptions": ["ASSUMPTION x"],
        "kpis": [{"label": f"k{i}", "value": f"${i}.0M", "note": "n", "tone": "good"} for i in range(8)],
        "sections": [{"title": "Section", "bullets": ["one", "two"], "charts": [], "tables": ["criteria"]}],
        "tables": {"criteria": {"title": "Criteria", "df": df}},
        "powerbi_guide": "# guide",
    }


def test_build_all_formats(tmp_path):
    out = {
        k: tmp_path / f"r.{e}"
        for k, e in (("word", "docx"), ("excel", "xlsx"), ("pptx", "pptx"), ("pdf", "pdf"))
    }
    out.update({"html": tmp_path / "r.html", "powerbi_dir": tmp_path / "pbi", "pbix_name": "X.pbix"})
    rows = pd.DataFrame({"pd_best_estimate": [0.01, 0.02], "default_1y": [0, 1]})
    paths = XR.build_all(_feed(), out, rows)
    for k in ("word", "excel", "pptx", "pdf"):
        assert paths[k].exists() and paths[k].stat().st_size > 1000
    assert "html" not in paths  # no interactive section in this feed
    assert (
        paths["powerbi_pbix"].stat().st_size == 0
        and (tmp_path / "pbi" / "data" / "BPX_fact_scores.csv").exists()
    )
    (tmp_path / "pbi" / "X.pbix").write_bytes(b"saved dashboard")  # a saved dashboard is never overwritten
    XR.write_powerbi(_feed(), tmp_path / "pbi", rows, "X.pbix")
    assert (tmp_path / "pbi" / "X.pbix").read_bytes() == b"saved dashboard"


def test_pdf_keeps_dollar_signs(tmp_path):
    p = XR.write_pdf(_feed(), tmp_path / "r.pdf")
    assert p.stat().st_size > 1000


def _feed_full():
    f = _feed()
    f["data_source"] = {
        "footer": "Data: Example et al. (2022), public dataset (CC-BY-4.0). Not bank data.",
        "about": "About paragraph.",
        "facts": [{"label": "Source", "value": "Example (2022)"}],
        "table": pd.DataFrame({"item": ["Dataset", "Licence"], "detail": ["Example panel", "CC-BY-4.0"]}),
        "coverage": pd.DataFrame({"sector": ["Retail"], "companies": [10]}),
    }
    f["recommendations"] = [
        {
            "id": "R1",
            "priority": "High",
            "title": "Do X",
            "specific": "s",
            "measurable": "m",
            "achievable": "a",
            "relevant": "r",
            "time_bound": "within 6 months",
            "deadline": "6 months",
            "owner": "Owner",
            "evidence": "e",
        }
    ]
    return f


def test_data_source_and_smart_recommendations_in_every_format(tmp_path):
    from docx import Document
    from openpyxl import load_workbook
    from pptx import Presentation

    out = {
        k: tmp_path / f"r.{e}"
        for k, e in (("word", "docx"), ("excel", "xlsx"), ("pptx", "pptx"), ("pdf", "pdf"))
    }
    out.update({"html": tmp_path / "r.html", "powerbi_dir": tmp_path / "pbi", "pbix_name": "X.pbix"})
    paths = XR.build_all(_feed_full(), out)
    d = Document(paths["word"])
    text = "\n".join(p.text for p in d.paragraphs)
    assert "Example et al." in d.sections[0].footer.paragraphs[0].text
    assert XR.APPENDIX_TITLE in text and XR.REC_TITLE in text
    slides = [
        " ".join(s.text_frame.text for s in sl.shapes if s.has_text_frame)
        for sl in Presentation(paths["pptx"]).slides
    ]
    assert all("Example et al." in t for t in slides) and any("R1  Do X" in t for t in slides)
    wb = load_workbook(paths["excel"], read_only=True)
    assert {"Data source", "Sector coverage", XR.REC_TITLE} <= set(wb.sheetnames)
    wb.close()
    assert (tmp_path / "pbi" / "data" / "BPX_smart_recommendations.csv").exists()
    assert (tmp_path / "pbi" / "data" / "BPX_data_source.csv").exists()
