# BP3 Power BI build guide

Open `BP3_Power_BI_Dashboard.pbix` in Power BI Desktop, load the CSV files in `data/` and save the dashboard over the placeholder.

## Model
- Fact: `BP3_fact_scores.csv` (one row per 2015-2017 company-year: fiscal_year, sector, size_band, grade, grade_label, grade_at_origination, stage, ecl_12m, ecl_lifetime, ecl_ifrs9, cecl, basel_reg_el, exposure, default_12m).
- Dimensions: `BP3_by_grade.csv` (join on grade), `BP3_scenarios.csv`.

## Measures
- IFRS 9 ECL = SUM(ecl_ifrs9); CECL = SUM(cecl); Coverage = DIVIDE([IFRS 9 ECL], SUM(exposure)); Stage-2 share = DIVIDE(CALCULATE(COUNTROWS(fact), fact[stage]=2), COUNTROWS(fact)); Capture = DIVIDE(CALCULATE(SUM(default_12m), fact[stage]=2), SUM(default_12m)).

## Pages
1. **Overview** - cards: IFRS 9 ECL, CECL, coverage, stage-2 share, capture; slicers on fiscal_year, stage, sector, size_band, grade_label.
2. **Provision** - stacked column of IFRS 9 ECL by fiscal_year and stage; line of CECL.
3. **Staging** - stage-2 share and default rate by grade_label; `BP3_staging.csv`.
4. **Back-test** - `BP3_term_backtest.csv` (defaults vs expected_ttc with the interval).
5. **Scenarios and sensitivities** - `BP3_scenarios.csv`, `BP3_sensitivities.csv` (bar of change_vs_frozen_pct).
6. **IFRS 9 vs CECL vs Basel** - `BP3_ifrs9_cecl_basel.csv`.
7. **Governance** - `BP3_criteria.csv`, `BP3_findings.csv`.

## SMART recommendations page
Load `BP3_smart_recommendations.csv`. Table visual: id, priority, title, deadline, owner; slicers on priority and owner; a card per recommendation showing specific, measurable, achievable, relevant and time_bound. Conditional formatting on priority: High red, Medium amber, Low blue.

## Data source - show it on every page
1. **Footer on every page** - add a text box at the bottom of each page with:
   > Data: Lombardo et al. (2022), public US listed-company bankruptcy dataset, github.com/sowide/bankruptcy_dataset (CC-BY-4.0). Not bank data. Exposure, interest rate and provision figures are illustrative; LGD is the real-loan LGD measured in BP5.
2. **About the data** - on the Overview page add a text box titled *About the data* with:
   > This report uses a public academic dataset of US companies listed on the NYSE (New York Stock Exchange) and NASDAQ, released by researchers at the University of Parma (Italy) and the University of Florida (US) for research and benchmarking (Lombardo et al., 2022). After the project's data-quality pipeline it holds 8,971 companies and 78,682 company-years from 1999 to 2018. It contains yearly accounting figures, not loans: no bank or financial institution supplied or owns it. A default means a Chapter 7 or Chapter 11 bankruptcy filing, which is stricter than a bank's Basel default (90+ days past due or unlikely to pay), so default rates are lower than a bank would record. The ECL (expected credit loss) is built on the BP2 rating grades; the book is an illustrative equal-exposure portfolio ($10.0M per company-year, LGD (loss given default) 55.8% from real SBA 7(a) loans (BP5), EIR (effective interest rate) 6%), not any institution's actual loans or provisions.
3. **Data page** - load `BP3_data_source.csv` (table visual: item, detail) and `BP3_sector_coverage.csv` (table + bar chart of company-years by sector).
