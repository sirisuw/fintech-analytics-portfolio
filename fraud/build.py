"""Build the synthetic fraud review case study using only the standard library."""

from itertools import groupby
import json
import math
from pathlib import Path
import random
import sqlite3
from statistics import fmean, pstdev


ROOT = Path(__file__).resolve().parent
SEED = 20261222
PURCHASES_PER_DAY = 320
TRAIN_DAYS, VALIDATION_DAYS, TEST_DAYS = 60, 25, 25
DAILY_CAPACITY = 18
REVIEW_COST, MISS_COST = 12, 250
THRESHOLDS = (0.55, 0.65, 0.70, 0.77, 0.82, 0.90)


def sigmoid(value):
    if value < 0:
        scaled = math.exp(value)
        return scaled / (1 + scaled)
    return 1 / (1 + math.exp(-value))


def simulate():
    """Generate independent purchases with four abstract inputs and a later label."""
    randomizer = random.Random(SEED)
    for day in range(1, TRAIN_DAYS + VALIDATION_DAYS + TEST_DAYS + 1):
        for _ in range(PURCHASES_PER_DAY):
            first, second, third, fourth = (randomizer.gauss(0, 1) for _ in range(4))
            drift = 0.18 if day > TRAIN_DAYS else 0
            log_odds = (
                -6.1 + 1.45 * first + 0.95 * second + 0.70 * third
                + 0.35 * fourth + 0.27 * first * third + drift
            )
            label = int(randomizer.random() < sigmoid(log_odds))
            yield day, (first, second, third, fourth), label


def fit_logistic(training):
    """Fit weighted logistic regression by batch gradient descent."""
    size = len(training)
    by_column = tuple(zip(*(features for _, features, _ in training)))
    centers = tuple(fmean(column) for column in by_column)
    scales = tuple(pstdev(column) or 1 for column in by_column)

    def standardize(features):
        return tuple((x - center) / scale for x, center, scale in zip(features, centers, scales))

    positives = sum(label for _, _, label in training)
    assert 0 < positives < size
    # Both classes contribute the same total weight. The mean training weight is one.
    weights = (size / (2 * (size - positives)), size / (2 * positives))
    examples = [
        (standardize(features), label, weights[label])
        for _, features, label in training
    ]

    coefficients = [0.0] * 5
    for _ in range(130):
        bias, w1, w2, w3, w4 = coefficients
        gradients = [0.0] * 5
        for (f1, f2, f3, f4), label, weight in examples:
            score = sigmoid(bias + w1 * f1 + w2 * f2 + w3 * f3 + w4 * f4)
            error = (score - label) * weight
            gradients[0] += error
            gradients[1] += error * f1
            gradients[2] += error * f2
            gradients[3] += error * f3
            gradients[4] += error * f4
        coefficients = [
            coefficient - 0.35 * (gradient / size + (0.008 * coefficient if i else 0))
            for i, (coefficient, gradient) in enumerate(zip(coefficients, gradients))
        ]

    def predict(features):
        bias, *slopes = coefficients
        return sigmoid(bias + sum(w * f for w, f in zip(slopes, standardize(features))))

    return predict


def score_rows(rows, model):
    return [(day, model(features), label) for day, features, label in rows]


def sql_thresholds(scored):
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("CREATE TABLE scores (day INTEGER, score REAL, outcome INTEGER)")
        connection.execute("CREATE TABLE thresholds (threshold REAL PRIMARY KEY)")
        connection.executemany("INSERT INTO scores VALUES (?, ?, ?)", scored)
        connection.executemany("INSERT INTO thresholds VALUES (?)", ((value,) for value in THRESHOLDS))
        query = (ROOT / "thresholds.sql").read_text(encoding="utf-8")
        arguments = {"capacity": DAILY_CAPACITY, "review_cost": REVIEW_COST, "miss_cost": MISS_COST}
        return [dict(row) for row in connection.execute(query, arguments)]
    finally:
        connection.close()


def verify_thresholds(scored, results):
    """Reconcile the query output with independent direct counts."""
    positives = sum(label for _, _, label in scored)
    days = set(day for day, _, _ in scored)
    previous_alerts = len(scored)
    assert [row["threshold"] for row in results] == list(THRESHOLDS)
    for row in results:
        cells = {(alerted, label): 0 for alerted in (False, True) for label in (0, 1)}
        queue = dict.fromkeys(days, 0)
        for day, score, label in scored:
            alerted = score >= row["threshold"]
            cells[alerted, label] += 1
            queue[day] += int(alerted)
        tp, fp, fn, tn = (cells[True, 1], cells[True, 0], cells[False, 1], cells[False, 0])
        alerts = tp + fp
        assert (row["tp"], row["fp"], row["fn"], row["tn"]) == (tp, fp, fn, tn)
        assert tp + fp + fn + tn == len(scored) and tp + fn == positives
        assert alerts <= previous_alerts
        assert (row["alerts"], row["days"]) == (alerts, len(days))
        assert row["days_over_capacity"] == sum(count > DAILY_CAPACITY for count in queue.values())
        assert row["peak_alerts"] == max(queue.values())
        assert row["cost"] == REVIEW_COST * alerts + MISS_COST * fn
        assert row["precision"] == (tp / alerts if alerts else None)
        assert row["recall"] == (tp / positives if positives else None)
        previous_alerts = alerts


def average_precision(scored):
    """Compute average precision from ranked records without splitting score ties."""
    ordered = sorted(scored, key=lambda row: -row[1])
    positives = sum(label for _, _, label in ordered)
    seen, hits, area = 0, 0, 0.0
    for _, group in groupby(ordered, key=lambda row: row[1]):
        outcomes = [label for _, _, label in group]
        count = sum(outcomes)
        seen += len(outcomes)
        hits += count
        area += (hits / seen) * (count / positives)
    return area


def integer(value):
    return f"{value:,}"


def rate(value):
    return "Unavailable" if value is None else f"{value:.1%}"


def cost(value):
    return chr(36) + integer(value)


def threshold_id(value):
    return f"score-{round(value * 100)}"


def bar(label, value, detail):
    return {"label": label, "value": value, "display": integer(value), "detail": detail}


def make_report(results, choice, test):
    default = choice["threshold"]
    days = len({day for day, _, _ in test})
    fraud_count = sum(label for _, _, label in test)
    prevalence = fraud_count / len(test)
    slots = DAILY_CAPACITY * days
    chart_max = math.ceil(max(slots, *(row["alerts"] for row in results)) / 100) * 100
    comparison = [
        [
            f'{row["threshold"]:.2f}', integer(row["alerts"]), rate(row["precision"]),
            rate(row["recall"]), integer(row["days_over_capacity"]), cost(row["cost"]),
        ]
        for row in results
    ]
    views = []
    for row in results:
        threshold = row["threshold"]
        daily = row["alerts"] / days
        relation = "below" if daily < DAILY_CAPACITY else "above" if daily > DAILY_CAPACITY else "at"
        views.append({
            "id": threshold_id(threshold),
            "label": f'{threshold:.2f}' + (" · Chosen on validation" if threshold == default else ""),
            "headline": f'{row["tp"]} of {fraud_count} fraud cases flagged',
            "summary": (
                f'The queue averages {daily:.1f} reviews a day, {relation} the illustrative '
                f'capacity of {DAILY_CAPACITY}. It exceeds daily capacity on '
                f'{row["days_over_capacity"]} of {days} test days.'
            ),
            "metrics": [
                {"label": "Review queue", "value": integer(row["alerts"]), "detail": f'{daily:.1f} alerts per day'},
                {"label": "Precision", "value": rate(row["precision"]), "detail": f'{row["tp"]} fraud cases among alerts'},
                {"label": "Recall", "value": rate(row["recall"]), "detail": f'{row["fn"]} fraud cases missed'},
                {
                    "label": "Scenario cost", "value": cost(row["cost"]),
                    "detail": f'{cost(REVIEW_COST)} per alert + {cost(MISS_COST)} per miss',
                },
            ],
            "chart": {
                "title": "Review workload and fraud outcomes",
                "caption": (
                    f'Counts over {days} held-out days. The capacity total combines '
                    f'{DAILY_CAPACITY} review slots per day.'
                ),
                "axis": "Transactions or review slots",
                "max": chart_max,
                "rows": [
                    bar("Review queue", row["alerts"], "All alerts sent to the review queue"),
                    bar("Capacity", slots, "Review slots across all test days"),
                    bar("Fraud flagged", row["tp"], "Synthetic fraud cases in the queue"),
                    bar("Fraud missed", row["fn"], "Synthetic fraud cases outside the queue"),
                ],
            },
            "table": {
                "title": "Threshold comparison on held-out days",
                "columns": ["Score cutoff", "Alerts", "Precision", "Recall", "Days over cap", "Cost"],
                "rows": comparison,
            },
        })
    return {
        "title": "Fraud Detection Model",
        "description": "An imbalanced classification and review-capacity case study using synthetic transactions.",
        "question": "Which score cutoff catches fraud within a review team's capacity?",
        "control": {"label": "Minimum review score", "default": threshold_id(default)},
        "views": views,
        "methods": [
            {
                "label": "Data and split",
                "text": (
                    f'All {PURCHASES_PER_DAY * (TRAIN_DAYS + VALIDATION_DAYS + TEST_DAYS):,} purchases are fictional. '
                    f'Fit on days 1–{TRAIN_DAYS}, choose the cutoff on the next {VALIDATION_DAYS} days, '
                    f'and evaluate on the last {days} days. The test set has {len(test):,} purchases and '
                    f'{fraud_count} fraud labels ({prevalence:.2%}).'
                ),
            },
            {
                "label": "Model and ranking",
                "text": (
                    f'Class-weighted logistic regression uses four simulated inputs. Scaling and weights come from '
                    f'training data. Test average precision is {average_precision(test):.1%}. Fraud prevalence '
                    f'({prevalence:.2%}) is the no-skill reference. The score is used for ranking and is uncalibrated.'
                ),
            },
            {
                "label": "Operating point",
                "text": (
                    f'On validation days, choose the lowest scenario-cost cutoff averaging no more than '
                    f'{DAILY_CAPACITY} alerts per day. Cutoff {default:.2f} averaged '
                    f'{choice["alerts"] / choice["days"]:.1f} alerts per day in validation. '
                    'The test grid shows sensitivity after the cutoff selection.'
                ),
            },
            {
                "label": "Scenario limits",
                "text": (
                    f'The assumed costs are {cost(REVIEW_COST)} per review and {cost(MISS_COST)} per missed case. '
                    'Cost treats every alert as reviewable. Days over capacity show where that assumption can fail. '
                    'These are illustrative simulation results.'
                ),
            },
        ],
    }


def main():
    records = list(simulate())
    train = [record for record in records if record[0] <= TRAIN_DAYS]
    validation = [record for record in records if TRAIN_DAYS < record[0] <= TRAIN_DAYS + VALIDATION_DAYS]
    test = [record for record in records if record[0] > TRAIN_DAYS + VALIDATION_DAYS]
    assert max(row[0] for row in train) < min(row[0] for row in validation)
    assert max(row[0] for row in validation) < min(row[0] for row in test)
    model = fit_logistic(train)

    validation_scores = score_rows(validation, model)
    validation_rows = sql_thresholds(validation_scores)
    verify_thresholds(validation_scores, validation_rows)
    feasible = [row for row in validation_rows if row["alerts"] <= row["days"] * DAILY_CAPACITY]
    assert feasible, "No candidate fits the mean review capacity"
    choice = min(feasible, key=lambda row: (row["cost"], row["alerts"], -row["threshold"]))

    test_scores = score_rows(test, model)
    test_rows = sql_thresholds(test_scores)
    verify_thresholds(test_scores, test_rows)
    prevalence = sum(label for _, _, label in test_scores) / len(test_scores)
    assert 0 < prevalence < 0.05
    assert average_precision(test_scores) > prevalence
    report = make_report(test_rows, choice, test_scores)
    (ROOT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    result = next(row for row in test_rows if row["threshold"] == choice["threshold"])
    print(
        f'Fraud: checked {len(test):,} test purchases at {len(THRESHOLDS)} cutoffs. '
        f'Validation cutoff {choice["threshold"]:.2f}: {result["alerts"]} test alerts, '
        f'{result["tp"]} fraud cases flagged, {result["fn"]} missed.'
    )


if __name__ == "__main__":
    main()

