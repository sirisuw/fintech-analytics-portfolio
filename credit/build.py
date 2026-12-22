"""Fit and evaluate a logistic model on a reproducible synthetic loan book."""

from argparse import ArgumentParser
from dataclasses import dataclass
from itertools import groupby
import json
import math
from pathlib import Path
import random
import sqlite3
from statistics import fmean, pstdev


ROOT = Path(__file__).resolve().parent
SEED = 72419
ACTUALS_CUTOFF = "2026-12"
TRAIN_END = "2024-06"
TEST_START = "2025-07"
COHORTS = {
    "all": "All loan products",
    "personal": "Personal loans",
    "auto": "Auto loans",
    "home": "Home improvement",
}
BANDS = ("Under 5%", "5% to <10%", "10% to <20%", "20% to <35%", "35% and above")
BAND_CUTS = (0.05, 0.10, 0.20, 0.35)


@dataclass(frozen=True)
class Loan:
    loan_id: int
    cohort: str
    vintage: str
    features: tuple[float, ...]
    defaulted: int


def sigmoid(value):
    return 1 / (1 + math.exp(-max(-35, min(35, value))))


def simulate():
    rng = random.Random(SEED)
    for month in range(36):
        vintage = f"{2023 + month // 12}-{month % 12 + 1:02}"
        for sequence in range(600):
            cohort = rng.choices(("personal", "auto", "home"), (5, 3, 2))[0]
            debt_share = rng.betavariate(3.5, 6.5)
            payment_share = rng.betavariate(2, 11)
            history_years = min(rng.gammavariate(2.7, 3.0), 30)
            delinquencies = rng.choices((0, 1, 2, 3), (74, 16, 7, 3))[0]
            term = rng.choice({"personal": (24, 36, 48), "auto": (36, 48, 60), "home": (36, 60, 72)}[cohort])
            cohort_effect = {"personal": 0.30, "auto": -0.20, "home": -0.10}[cohort]
            log_odds = (-3.9 + 3.4 * debt_share + 2.8 * payment_share - 0.075 * history_years
                        + 0.65 * delinquencies + 0.012 * term + cohort_effect)
            log_odds += 0.12 * (vintage >= TEST_START) + 1.0 * (debt_share > 0.55 and delinquencies > 0)
            log_odds += rng.gauss(0, 0.32)
            features = (debt_share, payment_share, history_years, delinquencies, term,
                        int(cohort == "auto"), int(cohort == "home"))
            yield Loan(month * 600 + sequence + 1, cohort, vintage, features,
                       int(rng.random() < sigmoid(log_odds)))


def fit_logistic(train):
    """Batch gradient descent on cross-entropy with a fixed small L2 penalty."""
    columns = list(zip(*(loan.features for loan in train)))
    scaling = [(fmean(column), pstdev(column) or 1.0) for column in columns]

    def prepare(features):
        return (1.0, *((value - mean) / scale
                       for value, (mean, scale) in zip(features, scaling)))

    matrix = [(prepare(loan.features), loan.defaulted) for loan in train]
    weights = [0.0] * (len(scaling) + 1)
    step = 0.35 / len(matrix)
    for _ in range(150):
        gradients = [0.0] * len(weights)
        for features, label in matrix:
            residual = sigmoid(sum(w * x for w, x in zip(weights, features))) - label
            for i, feature in enumerate(features):
                gradients[i] += residual * feature
        weights[0] -= step * gradients[0]
        for i in range(1, len(weights)):
            weights[i] -= step * gradients[i] + 0.0007 * weights[i]

    def predict(features):
        return sigmoid(sum(w * x for w, x in zip(weights, prepare(features))))

    return predict


def verify_ranking(rows, auc, ks):
    """Recompute ranking with average ranks, independently of the SQLite formula."""
    rows = sorted(rows)
    positive_total = sum(label for _, label in rows)
    negative_total = len(rows) - positive_total
    assert positive_total > 0 and negative_total > 0
    rank_sum = seen_positive = seen_negative = 0
    max_gap = 0
    for _, tied in groupby(rows, key=lambda pair: pair[0]):
        labels = [label for _, label in tied]
        hit = sum(labels)
        positions = seen_positive + seen_negative
        rank_sum += hit * (positions + (len(labels) + 1) / 2)
        seen_positive += hit
        seen_negative += len(labels) - hit
        max_gap = max(max_gap, abs(seen_positive / positive_total - seen_negative / negative_total))
    independent_auc = (rank_sum - positive_total * (positive_total + 1) / 2) / (positive_total * negative_total)
    assert math.isclose(independent_auc, auc, abs_tol=1e-12)
    assert math.isclose(max_gap, ks, abs_tol=1e-12)


def outcome_maturity(vintage):
    year, month = vintage.split("-")
    return f"{int(year) + 1}-{month}"


def held_out_rows():
    loans = list(simulate())
    train = [loan for loan in loans if loan.vintage <= TRAIN_END]
    test = [loan for loan in loans if loan.vintage >= TEST_START]
    assert len(loans) == 21_600 and len(train) == 10_800 and len(test) == 3_600
    assert len({loan.loan_id for loan in loans}) == len(loans)
    assert outcome_maturity(max(loan.vintage for loan in train)) < min(loan.vintage for loan in test)
    assert outcome_maturity(max(loan.vintage for loan in test)) <= ACTUALS_CUTOFF
    predict = fit_logistic(train)
    return [(loan.loan_id, loan.cohort, loan.vintage, predict(loan.features), loan.defaulted) for loan in test]


def pct(value):
    return f"{value:.1%}"


def make_report(rows):
    groups = {
        cohort: [(score, flag) for _, product, _, score, flag in rows
                 if cohort == "all" or product == cohort]
        for cohort in COHORTS
    }
    with sqlite3.connect(":memory:") as database:
        database.executescript((ROOT / "analysis.sql").read_text(encoding="utf-8"))
        database.executemany("INSERT INTO scored_loans VALUES (?, ?, ?, ?, ?)", rows)
        ranked = {cohort: (loans, defaults, auc, ks) for cohort, loans, defaults, auc, ks
                  in database.execute("SELECT * FROM ranking_metrics")}
        all_bands = {cohort: database.execute(
            "SELECT band, loans, defaults, mean_score FROM score_bands WHERE cohort = ? ORDER BY band",
            (cohort,)
        ).fetchall() for cohort in COHORTS}

    max_rate = max(defaults / loans for bands in all_bands.values() for _, loans, defaults, _ in bands)
    axis_top = max(10, math.ceil(max_rate * 10) * 10)
    views = []
    for cohort, label in COHORTS.items():
        count, defaults, auc, ks = ranked[cohort]
        group = groups[cohort]
        bands = all_bands[cohort]
        assert count == len(group) == sum(row[1] for row in bands)
        assert defaults == sum(flag for _, flag in group) == sum(row[2] for row in bands)
        for band, n, d, mean_score in bands:
            independent = [(score, outcome) for score, outcome in group
                           if 1 + sum(score >= cutoff for cutoff in BAND_CUTS) == band]
            assert n == len(independent) and d == sum(flag for _, flag in independent)
            assert math.isclose(mean_score, fmean(score for score, _ in independent), abs_tol=1e-12)
        verify_ranking(group, auc, ks)
        first, last = bands[0], bands[-1]
        low_rate, high_rate = first[2] / first[1], last[2] / last[1]
        chart_rows = [
            {"label": BANDS[band - 1], "value": d / n * 100,
             "display": pct(d / n), "detail": f"{d:,} defaults of {n:,} loans"}
            for band, n, d, _ in bands
        ]
        views.append({
            "id": cohort, "label": label,
            "headline": f"{pct(high_rate)} defaulted in the highest score band",
            "summary": f"The lowest band had a {pct(low_rate)} observed default rate. "
                       "Compare observed rates with mean model scores to see where the model overstates or understates risk.",
            "metrics": [
                {"label": "ROC AUC", "value": f"{auc:.3f}", "detail": "Ranking quality on the held-out loans"},
                {"label": "KS gap", "value": f"{ks * 100:.1f} pp", "detail": "Largest gap between score distributions"},
                {"label": "Default rate", "value": pct(defaults / count), "detail": f"{defaults:,} observed defaults"},
                {"label": "Test loans", "value": f"{count:,}", "detail": "Originated July to December 2025"},
            ],
            "chart": {"title": "Observed default rate by model score",
                      "caption": "Held-out loans grouped by predicted 12-month default probability.",
                      "axis": "Observed default rate (%)", "max": axis_top, "rows": chart_rows},
            "table": {
                "title": "Calibration by score band",
                "columns": ["Score band", "Loans", "Defaults", "Observed rate", "Mean score"],
                "rows": [[BANDS[b - 1], f"{n:,}", f"{d:,}", pct(d / n), pct(mean)]
                         for b, n, d, mean in bands],
            },
        })
    return {
        "title": "Credit risk model",
        "description": "Evaluate a logistic regression model on a simulated loan book.",
        "question": "Do higher scores identify loans that default more often?",
        "control": {"label": "Loan product", "default": "all"},
        "views": views,
        "methods": [
            {"label": "Simulation", "text": "21,600 fictional loans with one loan per simulated borrower. The outcome is default within 12 months. All outcomes are available by December 2026 in the simulation."},
            {"label": "Time split", "text": "Fit on January 2023 to June 2024 originations. Wait 12 months for the training outcomes to mature. Evaluate on July to December 2025 originations. Feature scaling and weights use training data only."},
            {"label": "SQL checks", "text": "SQLite computes fixed score bands, AUC, and KS for the held-out loans. Independent Python calculations reconcile counts, band means, and rank statistics."},
            {"label": "Limits", "text": "The simulated outcome is related to the model inputs by design. The exercise tests implementation and interpretation. It cannot establish performance on real borrowers or support lending decisions."},
        ],
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "report.json")
    args = parser.parse_args()
    report = make_report(held_out_rows())
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Credit: reconciled 3,600 held-out loans and AUC/KS in four views. Wrote {args.output.name}.")


if __name__ == "__main__":
    main()
