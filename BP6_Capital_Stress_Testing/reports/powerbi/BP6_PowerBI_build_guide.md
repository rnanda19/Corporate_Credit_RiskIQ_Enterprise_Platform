# BP6 Power BI build guide

Open `BP6_Power_BI_Dashboard.pbix` in Power BI Desktop, load the CSV files in `data/` and save the dashboard over the placeholder.

## Model
- Fact: `BP6_fact_scores.csv` (one row per performing company-year 2015-2017: fiscal_year, sector, size_band, grade, pd_ttc, pd_reg, rw_airb, rw_firb, exposure_usd, capital_airb_usd, expected_loss_usd, pd_severe, pd_sba_replay). No default outcomes and no identifiers.

## Measures
- Years = DISTINCTCOUNT(fact[fiscal_year]); Exposure = DIVIDE(SUM(fact[exposure_usd]), [Years]); RWA = DIVIDE(SUMX(fact, fact[rw_airb] * fact[exposure_usd]), [Years]); Capital = [RWA] / 12.5; Average RW = DIVIDE([RWA], [Exposure]); Expected loss = DIVIDE(SUM(fact[expected_loss_usd]), [Years]); Severe EL = DIVIDE(SUMX(fact, fact[pd_severe] * 0.6007 * fact[exposure_usd]), [Years]).

## Pages
1. **Overview** - cards for the measures; slicers on fiscal_year, sector, size_band, grade.
2. **Stress** - `BP6_scenarios.csv` (expected loss, RWA, CET1 by scenario); `BP6_sensitivities.csv`.
3. **Capital plan** - `BP6_capital_need.csv`, `BP6_actions.csv`.
4. **Approach and pricing** - `BP6_approach.csv`, `BP6_pricing.csv` (minimum spread per grade).
5. **Validation** - `BP6_criteria.csv`, `BP6_monte_carlo.csv`, `BP6_backtest.csv`.
6. **Governance** - `BP6_findings.csv`, `BP6_monitoring.csv`, `BP6_model_card.csv`.

## SMART recommendations page
Load `BP6_smart_recommendations.csv`. Table visual: id, priority, title, deadline, owner; slicers on priority and owner; a card per recommendation showing specific, measurable, achievable, relevant and time_bound. Conditional formatting on priority: High red, Medium amber, Low blue.

## Data source - show it on every page
1. **Footer on every page** - add a text box at the bottom of each page with:
   > Data: Lombardo et al. (2022) US listed-company dataset, github.com/sowide/bankruptcy_dataset (CC-BY-4.0) - not bank data; LGD from SBA 7(a) FOIA loans, data.sba.gov (public domain). Exposure, capital base and cost of equity are ASSUMPTIONS.
2. **About the data** - on the Overview page add a text box titled *About the data* with:
   > The book is the 9,504 performing company-years of 2015-2017 in a public academic dataset of US companies listed on the NYSE (New York Stock Exchange) and NASDAQ (Lombardo et al., 2022, University of Parma and University of Florida), graded by BP2 on the BP1 PDs (probabilities of default). It holds yearly accounts, not loans, and no bank supplied or owns it; a default is a Chapter 7 or 11 bankruptcy filing, stricter than the Basel default, so PDs and capital are lower than a bank would record. The LGD (loss given default) comes from BP5, measured on real charged-off U.S. Small Business Administration (SBA) 7(a) loans (data.sba.gov, public domain) - small-business loans used as the best public proxy for the corporate book. Each company-year carries an illustrative exposure of $10.0M; the starting CET1 (Common Equity Tier 1) ratio of 12% and the 12% cost of equity are ASSUMPTIONS. The capital formula is the Basel Committee's (CRE31), checked against its 19 published risk weights.
3. **Data page** - load `BP6_data_source.csv` (table visual: item, detail) and `BP6_sector_coverage.csv` (table + bar chart of company-years by sector).
