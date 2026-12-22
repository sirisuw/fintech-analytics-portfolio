# Fraud Detection Model

[Open the fraud detection demo](https://sirisuw.github.io/fintech-analytics-portfolio/#fraud)

A synthetic transaction review case study. Change the review score cutoff to compare the queue size, precision, recall, and scenario cost.

## Rebuild

Run `python fraud/build.py` from the portfolio root or `python build.py` from this directory. The build generates `report.json` locally. It requires Python 3.9+ and SQLite 3.30+ with no additional packages.

## Result

The validation-selected cutoff of 0.77 flagged 88 of 143 held-out fraud cases. The queue averaged 18.9 alerts per day against a target of 18, with 12 of 25 days above target. Raising the test scenario to 0.82 left 1 overloaded day and caught 77 cases. That comparison exposes the trade-off between the staffing target and cases found. Any change to the operating cutoff would need fresh validation.

## Method

- **Simulation.** 35,200 independent purchases across 110 days. The deterministic generator creates four abstract signals and a later fraud outcome. The dashboard shows aggregate counts.
- **Model.** The first 60 days train a class-weighted logistic regression. Only training records determine scaling and weights. The next 25 days select the cutoff, then the last 25 evaluate it. Scores are used for ranking and are uncalibrated.
- **Cutoff.** Choose the lowest-cost validation cutoff that averages no more than 18 alerts per day. The illustrative cost model assumes $12 for each alert reviewed and $250 for each missed fraud case. Cost assumes each alert can be reviewed. Daily queue pressure is reported separately.
- **SQL.** [thresholds.sql](thresholds.sql) aggregates the confusion matrix by cutoff and day, then derives precision, recall, and cost. The builder reconciles every cell against independent Python counts for both validation and test, and checks that the test ranking improves on the no-skill prevalence reference.
