# Fintech Analytics Portfolio

[Explore the live portfolio](https://sirisuw.github.io/fintech-analytics-portfolio/)

Three interactive case studies for BI and data analyst roles. Each starts with a decision, exposes the supporting numbers, and links to reproducible code.

| Case study | Decision | Evidence |
| --- | --- | --- |
| [Fraud Detection](fraud/README.md) | How should a review team trade off missed fraud against alert volume? | A classifier evaluated on synthetic holdout transactions, SQL threshold metrics, and explicit review assumptions. |
| [Credit Risk](credit/README.md) | How well do model scores rank default risk in a synthetic cohort? | Logistic regression, holdout ranking checks, and SQL aggregation of score bands. |
| [Payments Ledger](ledger/README.md) | Which settlement differences should operations investigate? | A local API, integer-cent double-entry postings, and SQL reconciliation. |

## Run the preview

Open the generated index.html and choose a project. Each project has a scenario selector, a chart, drill-down data, and methods. The page works offline.

With Python 3.11+ and SQLite 3.37+, run the build from this directory to regenerate the three reports and the preview.

```text
python build.py
```

Run the ledger API locally using its README. The live demo shows the reconciliation snapshot. See the project READMEs for data generation, verification, and the ledger API instructions. The dataset scenarios are synthetic. These case studies are educational and make no claims about real borrowers, payments, or fraud patterns.
