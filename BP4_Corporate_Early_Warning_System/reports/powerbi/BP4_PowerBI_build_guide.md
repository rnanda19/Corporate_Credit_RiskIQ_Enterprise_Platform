# BP4 Power BI build guide

Open `BP4_Power_BI_Dashboard.pbix` in Power BI Desktop, load the CSV files in `data/` and save the dashboard over the placeholder.

## Model
- Fact: `BP4_fact_scores.csv` (one row per 2015-2017 company-year: fiscal_year, sector, size_band, grade, grade_label, on_watch_list, tier, alerted, score, default_next_year, default_second_year, top_reasons).

## Measures
- Alerted share = AVERAGE(fact[alerted]); Capture = DIVIDE(CALCULATE(SUM(fact[default_next_year]), fact[alerted]=1), SUM(fact[default_next_year])); Watch-list capture = DIVIDE(CALCULATE(SUM(fact[default_next_year]), fact[on_watch_list]=1), SUM(fact[default_next_year])); Default rate = AVERAGE(fact[default_next_year]).

## Pages
1. **Overview** - cards: alerted share, capture, watch-list capture, second-year capture; slicers on fiscal_year, tier, on_watch_list, sector, size_band.
2. **Tiers** - default rate by tier (`BP4_by_tier.csv`).
3. **Watch list vs alerts** - `BP4_lists.csv`.
4. **Workload** - `BP4_workload.csv`.
5. **Loss view** - `BP4_loss.csv`, `BP4_loss_reduction.csv`.
6. **Trade-off** - `BP4_tradeoff.csv`.
7. **Governance** - `BP4_criteria.csv`, `BP4_findings.csv`.

## SMART recommendations page
Load `BP4_smart_recommendations.csv`. Table visual: id, priority, title, deadline, owner; slicers on priority and owner; a card per recommendation showing specific, measurable, achievable, relevant and time_bound. Conditional formatting on priority: High red, Medium amber, Low blue.

## Data source - show it on every page
1. **Footer on every page** - add a text box at the bottom of each page with:
   > Data: Lombardo et al. (2022), public US listed-company bankruptcy dataset, github.com/sowide/bankruptcy_dataset (CC-BY-4.0). Not bank data. Review hours, exposure and loss figures are illustrative; LGD is the real-loan LGD measured in BP5.
2. **About the data** - on the Overview page add a text box titled *About the data* with:
   > This report uses a public academic dataset of US companies listed on the NYSE (New York Stock Exchange) and NASDAQ, released by researchers at the University of Parma (Italy) and the University of Florida (US) for research and benchmarking (Lombardo et al., 2022). After the project's data-quality pipeline it holds 8,971 companies and 78,682 company-years from 1999 to 2018. It contains yearly accounting figures, not loans: no bank or financial institution supplied or owns it. A default means a Chapter 7 or Chapter 11 bankruptcy filing, which is stricter than a bank's Basel default (90+ days past due or unlikely to pay), so default rates are lower than a bank would record. The early-warning alerts are built on the BP1 PDs, the BP2 rating grades and year-on-year changes in the accounts; dollar figures use an illustrative equal exposure ($10.0M per company-year, LGD (loss given default) 55.8% from real SBA 7(a) loans, BP5) and review hours are assumptions, not any institution's actual loans, losses or staffing.
3. **Data page** - load `BP4_data_source.csv` (table visual: item, detail) and `BP4_sector_coverage.csv` (table + bar chart of company-years by sector).
