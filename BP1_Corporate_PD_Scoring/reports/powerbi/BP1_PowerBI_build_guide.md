# BP1 Power BI dashboard - build guide

`BP1_Power_BI_Dashboard.pbix` is an **empty placeholder**. Build the dashboard in Power BI Desktop and save it over this file.

## 1. Load the data (Get data -> Text/CSV, folder `data/`)
| Table | File | Grain |
|---|---|---|
| FactScores | BP1_fact_scores.csv | one row per test company-year (2015-2017) |
| Criteria | BP1_criteria.csv | frozen criteria results |
| DecisionValue | BP1_decision_value.csv | decline rate |
| CVByFold | BP1_cv_by_fold.csv | cross-validation fold |
| Findings | BP1_findings.csv | finding |
| KPIs | BP1_kpis.csv | headline indicator |

## 2. Suggested measures (DAX)
```
Company years = COUNTROWS(FactScores)
Defaults = SUM(FactScores[default_1y])
Default rate = DIVIDE([Defaults], [Company years])
Expected defaults = SUM(FactScores[pd_best_estimate])
Mean PD (best estimate) = AVERAGE(FactScores[pd_best_estimate])
Mean PD (regulatory) = AVERAGE(FactScores[pd_regulatory])
Mean IRB risk weight = AVERAGE(FactScores[risk_weight])
Observed vs expected = DIVIDE([Defaults], [Expected defaults])
```

## 3. Suggested pages
1. **Overview** - cards: Defaults, Expected defaults, Mean PD; slicers: fiscal_year, sector, size_band, pd_band.
2. **Calibration** - clustered column: Defaults vs Expected defaults by pd_band.
3. **Decisions** - line chart from DecisionValue: model_defaults_caught and altman_defaults_caught by decline_rate_pct.
4. **Capital** - column: Mean IRB risk weight by reg_band, constant line at 1.00 (standardised 100%).
5. **Governance** - table visuals: Criteria, Findings.

AUC is not additive, so it is not recomputed in Power BI; use the KPIs table (test AUC 0.923) or the HTML report, which recomputes AUC live for any filter.

## SMART recommendations page
Load `BP1_smart_recommendations.csv`. Table visual: id, priority, title, deadline, owner; slicers on priority and owner; a card per recommendation showing specific, measurable, achievable, relevant and time_bound. Conditional formatting on priority: High red, Medium amber, Low blue.

## Data source - show it on every page
1. **Footer on every page** - add a text box at the bottom of each page with:
   > Data: Lombardo et al. (2022), public US listed-company bankruptcy dataset, github.com/sowide/bankruptcy_dataset (CC-BY-4.0). Not bank data. Exposure, value and capital figures are illustrative; value figures use the real-loan LGD measured in BP5.
2. **About the data** - on the Overview page add a text box titled *About the data* with:
   > This report uses a public academic dataset of US companies listed on the NYSE (New York Stock Exchange) and NASDAQ, released by researchers at the University of Parma (Italy) and the University of Florida (US) for research and benchmarking (Lombardo et al., 2022). After the project's data-quality pipeline it holds 8,971 companies and 78,682 company-years from 1999 to 2018. It contains yearly accounting figures, not loans: no bank or financial institution supplied or owns it. A default means a Chapter 7 or Chapter 11 bankruptcy filing, which is stricter than a bank's Basel default (90+ days past due or unlikely to pay), so default rates are lower than a bank would record. Company names are anonymised and the original data vendor is not disclosed. The dataset stands in for a bank's corporate loan portfolio; exposure, margin and capital figures are illustrative assumptions, not any institution's actual figures. Value figures use the LGD (loss given default) of 55.8% measured on real SBA 7(a) loans in BP5; capital uses the supervisory foundation-IRB LGD of 40%.
3. **Data page** - load `BP1_data_source.csv` (table visual: item, detail) and `BP1_sector_coverage.csv` (table + bar chart of company-years by sector).
