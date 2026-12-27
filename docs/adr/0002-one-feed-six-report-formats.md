# 0002 - One report feed per business problem drives all six report formats

- Status: accepted · Date: 2026-12-20

## Context
Executives read Word or PDF, analysts Excel, committees PowerPoint, and dashboards need data tables. Hand-copied
figures drift apart, and one wrong number destroys trust in the whole pack.

## Decision
Notebook `05` builds one feed (`BP*_rollup.json` plus tables) and `src/reporting/exec_report.py` renders Word, Excel,
PowerPoint, PDF, interactive HTML and the Power BI pack from it. Every format carries a "same truth" block with the
content hash. The executive rollup, the GitHub Pages site and the README results table read the same feeds; a test
fails if the README disagrees.

## Consequences
Changing a number means re-running notebook `05`, never editing a report. Cross-format checks compare every KPI.
