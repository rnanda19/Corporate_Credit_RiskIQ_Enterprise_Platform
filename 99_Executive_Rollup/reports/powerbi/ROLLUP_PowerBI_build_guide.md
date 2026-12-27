# Executive rollup Power BI build guide

Open `ROLLUP_Power_BI_Dashboard.pbix` in Power BI Desktop, load the CSV files in `data/` and save over the placeholder.

## Model
- Fact: `ROLLUP_fact_scores.csv` (one row per business-problem recommendation: bp, id, priority, title, SMART parts, deadline, owner).

## Pages
1. **Scorecard** - `ROLLUP_scorecard.csv` (criteria, decision, key result per BP) and `ROLLUP_kpis.csv` cards.
2. **Value** - `ROLLUP_value.csv`, a column chart per category (never summed across categories); a what-if LGD parameter multiplying the published figures by LGD / 0.40.
3. **Findings** - `ROLLUP_open_findings.csv` with slicers on bp and severity.
4. **Recommendations** - fact table with slicers on bp, priority and owner.
5. **Evidence** - `ROLLUP_inventory.csv`, `ROLLUP_evidence.csv`, `ROLLUP_regulatory.csv`.

## SMART recommendations page
Load `ROLLUP_smart_recommendations.csv`. Table visual: id, priority, title, deadline, owner; slicers on priority and owner; a card per recommendation showing specific, measurable, achievable, relevant and time_bound. Conditional formatting on priority: High red, Medium amber, Low blue.

## Data source - show it on every page
1. **Footer on every page** - add a text box at the bottom of each page with:
   > Data: Lombardo et al. (2022) US listed-company dataset, github.com/sowide/bankruptcy_dataset (CC-BY-4.0) - not bank data; LGD from SBA 7(a) FOIA loans, data.sba.gov (public domain). Exposure, capital base and cost of equity are ASSUMPTIONS.
2. **About the data** - on the Overview page add a text box titled *About the data* with:
   > Two public datasets sit behind the six business problems. BP1-BP4 and BP6 use a public academic dataset of US companies listed on the NYSE (New York Stock Exchange) and NASDAQ (Lombardo et al., 2022, University of Parma and University of Florida): yearly accounts, not loans; a default is a Chapter 7 or 11 bankruptcy filing, stricter than the Basel default. BP5 uses the U.S. Small Business Administration (SBA) 7(a) loan-level files published at data.sba.gov (public domain): 1,976,761 real loans made by US lenders with an SBA guarantee, release as of 2026-09-30. No bank supplied or owns either dataset. Dollar figures use an illustrative equal exposure of $10.0M per company-year; the capital base and the cost of equity are ASSUMPTIONS. This rollup reads the six business problems' saved results and recomputes no model.
3. **Data page** - load `ROLLUP_data_source.csv` (table visual: item, detail) and `ROLLUP_sector_coverage.csv` (table + bar chart of company-years by sector).
