# BP2 Power BI build guide

Open `BP2_Power_BI_Dashboard.pbix` in Power BI Desktop, load the CSV files in `data/` and save the dashboard over the placeholder.

## Model
- Fact: `BP2_fact_scores.csv` (one row per test company-year: fiscal_year, sector, size_band, grade, grade_label, pd_best_estimate, pd_regulatory, grade_pd, grade_pd_regulatory, default_1y, risk_weight).
- Dimensions: `BP2_master_scale.csv` (join on grade label), `BP2_approval_tiers.csv`.

## Pages
1. **Overview** - cards: company-years, defaults, expected defaults (SUM grade_pd), grades rejected; slicers on fiscal_year, sector, size_band, grade_label.
2. **Calibration by grade** - clustered column: defaults vs expected by grade_label; table `BP2_test_by_grade.csv` with conditional formatting on traffic_light (green / amber / red).
3. **Distribution** - column chart of company-years by grade_label with a 30% constant line.
4. **Watch list** - `BP2_watch_list.csv`: share of book (columns) and share of defaults (line) by entry grade.
5. **Capital and pricing** - `BP2_capital_by_grade.csv`, `BP2_pricing_grid.csv` (stacked columns: expected_loss_bps, capital_charge_bps, cost_bps).
6. **Governance** - `BP2_criteria.csv`, `BP2_findings.csv`.

## SMART recommendations page
Load `BP2_smart_recommendations.csv`. Table visual: id, priority, title, deadline, owner; slicers on priority and owner; a card per recommendation showing specific, measurable, achievable, relevant and time_bound. Conditional formatting on priority: High red, Medium amber, Low blue.

## Data source - show it on every page
1. **Footer on every page** - add a text box at the bottom of each page with:
   > Data: Lombardo et al. (2022), public US listed-company bankruptcy dataset, github.com/sowide/bankruptcy_dataset (CC-BY-4.0). Not bank data. Exposure, capital and pricing figures are illustrative.
2. **About the data** - on the Overview page add a text box titled *About the data* with:
   > This report uses a public academic dataset of US companies listed on the NYSE (New York Stock Exchange) and NASDAQ, released by researchers at the University of Parma (Italy) and the University of Florida (US) for research and benchmarking (Lombardo et al., 2022). After the project's data-quality pipeline it holds 8,971 companies and 78,682 company-years from 1999 to 2018. It contains yearly accounting figures, not loans: no bank or financial institution supplied or owns it. A default means a Chapter 7 or Chapter 11 bankruptcy filing, which is stricter than a bank's Basel default (90+ days past due or unlikely to pay), so default rates and grade PDs are lower than a bank would record. The grades are built on the BP1 model's PDs (probabilities of default); exposure, capital and pricing figures are illustrative assumptions, not any institution's actual figures. Capital and pricing use the supervisory foundation-IRB LGD (loss given default) of 40%.
3. **Data page** - load `BP2_data_source.csv` (table visual: item, detail) and `BP2_sector_coverage.csv` (table + bar chart of company-years by sector).
