# BP5 Power BI build guide

Open `BP5_Power_BI_Dashboard.pbix` in Power BI Desktop, load the CSV files in `data/` and save the dashboard over the placeholder.

## Model
- Fact: `BP5_fact_scores.csv` (one row per FY2010-2014 test charge-off: approval_fy, charge_off_year, size_band, term_band, segment, collateral, revolver, sector, region, programme, guarantee_band, approved_usd, charge_off_usd, lgd_realised, lgd_predicted, lgd_downturn, lender_loss_usd).

## Measures
- Realised LGD = AVERAGE(fact[lgd_realised]); Predicted LGD = AVERAGE(fact[lgd_predicted]); Error (pp) = 100 * ([Predicted LGD] - [Realised LGD]); Dollar LGD = DIVIDE(SUM(fact[charge_off_usd]), SUM(fact[approved_usd])); Lender share = DIVIDE(SUM(fact[lender_loss_usd]), SUM(fact[charge_off_usd])).

## Pages
1. **Overview** - cards for the measures; slicers on approval_fy, size_band, term_band, collateral, revolver, sector.
2. **Real-loan LGD** - `BP5_lgd_scenarios.csv` bar chart; a what-if LGD parameter (10-100%) multiplying `BP5_restatement.csv` published_usd by LGD / 0.40.
3. **Validation** - `BP5_segments_test.csv`, `BP5_deciles.csv`, `BP5_by_chargeoff_year.csv`.
4. **Drivers** - `BP5_drivers_test.csv`, `BP5_reason_codes.csv`.
5. **Monitoring** - `BP5_monitoring_recent.csv`, `BP5_segment_shift.csv`.
6. **Governance** - `BP5_criteria.csv`, `BP5_findings.csv`, `BP5_model_card.csv`.

## SMART recommendations page
Load `BP5_smart_recommendations.csv`. Table visual: id, priority, title, deadline, owner; slicers on priority and owner; a card per recommendation showing specific, measurable, achievable, relevant and time_bound. Conditional formatting on priority: High red, Medium amber, Low blue.

## Data source - show it on every page
1. **Footer on every page** - add a text box at the bottom of each page with:
   > Data: U.S. Small Business Administration 7(a) FOIA loan-level data, data.sba.gov (public domain) - real loans, not any bank's internal book. BP3 / BP4 figures re-stated from Lombardo et al. (2022), github.com/sowide/bankruptcy_dataset. Size-matched proxy is an ASSUMPTION.
2. **About the data** - on the Overview page add a text box titled *About the data* with:
   > This report uses the U.S. Small Business Administration (SBA) 7(a) loan-level files published under the Freedom of Information Act (FOIA) at data.sba.gov - every 7(a) loan approved since fiscal year (FY) 1991, release as of 2026-09-30. After the project's data-quality rules it holds 1,971,895 certified loans (1,704,745 disbursed, 217,431 charged off). These are real loans made by US banks and other lenders with an SBA guarantee, published by the US government - not any single bank's internal book. Borrower and lender names and addresses were never read. A default here is a charge-off; loss is the gross charge-off amount (recoveries after charge-off are not published), and LGD (loss given default) is loss divided by the approved amount. The borrowers are US small businesses, not the listed corporates of BP1-BP4 (Lombardo et al. 2022, which has no loss amounts), so SBA LGD is real-loan evidence for the corporate book's LGD, not a like-for-like transfer.
3. **Data page** - load `BP5_data_source.csv` (table visual: item, detail) and `BP5_sector_coverage.csv` (table + bar chart of company-years by sector).
