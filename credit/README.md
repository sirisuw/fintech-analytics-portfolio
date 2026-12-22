# Credit risk model

[Open the credit risk demo](https://sirisuw.github.io/fintech-analytics-portfolio/#credit)

How well does a logistic regression model rank loans by the chance of default within 12 months? This project follows a simulated loan book from origination features through model fitting, SQL checks, and an interactive evaluation by loan product.

## Rebuild

Run from the portfolio directory with Python 3.10 or later and SQLite 3.25 or later.

```sh
python credit/build.py
```

The build writes `credit/report.json`. The parent portfolio build embeds that report in its static preview. No dataset download or Python package installation is required.

## Method

- The fixed-seed simulation creates 21,600 fictional loans dated January 2023 through December 2025. Each row represents a unique simulated borrower. Features available at origination are debt-to-income share, payment-to-income share, credit history in years, recent delinquencies, loan term, and product.
- Logistic regression minimizes cross-entropy by gradient descent with a fixed L2 penalty. It fits 10,800 loans originated January 2023 to June 2024. Feature scaling uses only those rows. The next 12 origination months are left out to allow the training outcomes to mature before evaluating the 3,600 loans originated July to December 2025.
- [SQLite analysis](analysis.sql) groups the held-out loans into fixed score bands and calculates ROC AUC and the Kolmogorov–Smirnov gap (KS). AUC measures how often a randomly chosen default receives a higher score than a randomly chosen non-default, with ties counted as half. KS is the largest absolute difference between their cumulative score distributions.
- The score-band table compares the observed default rate with the mean predicted score. The builder independently checks the counts, average scores, AUC, and KS in Python for the full evaluation population and each product.

The simulator deliberately links defaults to origination features. These scores describe a fictional exercise. Real underwriting would require separate validation, fairness review, and additional controls.
