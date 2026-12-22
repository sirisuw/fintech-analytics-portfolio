"""Build the BI dashboard payload from a fresh synthetic SQLite ledger."""
import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path

from ledger import connect, reconcile
from seed import AS_OF, fixture, seed


ROOT = Path(__file__).resolve().parent
STATUSES = {
    "matched": "Matched",
    "amount_mismatch": "Amount mismatch",
    "missing_bank": "Missing in bank",
    "missing_ledger": "Missing in ledger",
}
VIEWS = [
    ("all", "All references", "Find the gaps between captures and bank settlements.",
     "Match on reference, then compare amounts. Investigate every unmatched side or amount difference."),
    ("review", "Review queue", "Review differences before closing the settlement period.",
     "These references need evidence from the two systems. A difference at the cutoff can be caused by timing."),
    ("amount_mismatch", "Amount mismatch", "Both records exist. The amounts differ.",
     "Use the signed difference to see which side is higher. Check fee treatment, currency or a partial settlement."),
    ("missing_bank", "Missing in bank", "The ledger has a capture with no bank row.",
     "Compare the next bank extract with the same reference list to distinguish a late settlement from a missing record."),
    ("missing_ledger", "Missing in ledger", "The bank has a settlement with no ledger capture.",
     "Check the capture references before posting an adjustment or routing the issue to engineering."),
]


def currency(value):
    if value is None:
        return "—"
    whole, cents = divmod(abs(value), 100)
    return f"{'-' if value < 0 else ''}${whole:,}.{cents:02d}"


def verify_rows(connection, rows):
    """Reconcile fixture lists independently and check the posting invariants."""
    captures, settlements = fixture()
    assert connection.execute("PRAGMA foreign_key_check").fetchone() is None
    invalid = connection.execute(
        """SELECT p.payment_id
           FROM payments AS p LEFT JOIN journal_lines AS j USING (payment_id)
           GROUP BY p.payment_id
           HAVING count(j.account) != 2 OR sum(j.debit_cents) != p.amount_cents
               OR sum(j.credit_cents) != p.amount_cents"""
    ).fetchall()
    assert not invalid, "Every capture must have two balanced journal lines."
    ledger = {reference: cents for reference, _, cents in captures}
    bank = {reference: cents for reference, _, cents in settlements}
    actual = {row["reference"]: (row["ledger_cents"], row["bank_cents"]) for row in rows}
    assert len(actual) == len(rows), "A reference must appear once."
    assert actual == {ref: (ledger.get(ref), bank.get(ref)) for ref in ledger.keys() | bank.keys()}
    expected = Counter(
        "missing_ledger" if l is None else "missing_bank" if b is None
        else "matched" if l == b else "amount_mismatch"
        for l, b in actual.values()
    )
    assert Counter(row["status"] for row in rows) == expected
    for row in rows:
        assert row["gap_cents"] == (row["bank_cents"] or 0) - (row["ledger_cents"] or 0)


def chart_rows(rows, view_id):
    if view_id in ("all", "review"):
        counts = Counter(row["status"] for row in rows)
        keys = STATUSES if view_id == "all" else list(STATUSES)[1:]
        marks = [(STATUSES[key], counts[key], "Unique references") for key in keys]
        return "References by status", "How each reference reconciled at the cutoff.", marks
    biggest = sorted(rows, key=lambda row: (-abs(row["gap_cents"]), row["reference"]))[:5]
    marks = [
        (row["reference"], abs(row["gap_cents"]), "Bank less ledger: " + currency(row["gap_cents"]))
        for row in biggest
    ]
    return "Largest differences by reference", "Bar lengths show absolute differences. The detail shows the signed gap.", marks


def make_view(spec, all_rows):
    view_id, label, headline, summary = spec
    if view_id == "all":
        rows = all_rows
    elif view_id == "review":
        rows = [row for row in all_rows if row["status"] != "matched"]
    else:
        rows = [row for row in all_rows if row["status"] == view_id]
    review = sum(row["status"] != "matched" for row in rows)
    if view_id == "all":
        headline = f"{review} of {len(rows)} payment references need review."
    abs_gap = sum(abs(row["gap_cents"]) for row in rows)
    title, caption, marks = chart_rows(rows, view_id)
    status_chart = view_id in ("all", "review")
    busiest = sorted(rows, key=lambda row: (-abs(row["gap_cents"]), row["reference"]))[:8]
    return {
        "id": view_id,
        "label": label,
        "headline": headline,
        "summary": summary,
        "metrics": [
            {"label": "References", "value": str(len(rows)), "detail": "Unique references in this view"},
            {"label": "Needs review", "value": str(review), "detail": "Unmatched or different amounts"},
            {"label": "Ledger captures", "value": currency(sum(row["ledger_cents"] or 0 for row in rows)),
             "detail": "Clearing debits for these references"},
            {"label": "Absolute gap", "value": currency(abs_gap), "detail": "Sum of absolute differences, before timing checks"},
        ],
        "chart": {
            "title": title,
            "caption": caption,
            "axis": "References" if status_chart else "Absolute gap (USD)",
            "max": max(1, max((value if status_chart else value / 100) for _, value, _ in marks)),
            "rows": [
                {"label": mark, "value": value if status_chart else value / 100,
                 "display": str(value) if status_chart else currency(value), "detail": detail}
                for mark, value, detail in marks
            ],
        },
        "table": {
            "title": "Largest differences in this view",
            "columns": ["Reference", "Status", "Ledger", "Bank", "Bank less ledger"],
            "rows": [
                [r["reference"], STATUSES[r["status"]], currency(r["ledger_cents"]),
                 currency(r["bank_cents"]), currency(r["gap_cents"])]
                for r in busiest
            ],
        },
    }


def report():
    with closing(connect(":memory:")) as connection:
        seed(connection)
        rows = reconcile(connection, AS_OF)
        verify_rows(connection, rows)
    return {
        "title": "Payments Ledger API",
        "description": "Trace fictional payment captures from a balanced journal to a bank reconciliation queue.",
        "question": "Which settlement differences should operations investigate before close?",
        "control": {"label": "Reconciliation view", "default": "all"},
        "views": [make_view(spec, rows) for spec in VIEWS],
        "methods": [
            {"label": "Source and cutoff", "text": "All records are fictional USD amounts. The capture journal and bank extract are compared as of January 31, 2026."},
            {"label": "Double entry", "text": "Each capture debits payment clearing and credits merchant payable in integer cents. Both lines and the idempotency record commit together."},
            {"label": "SQL reconciliation", "text": "A union of reference keys preserves a payment that appears on either side. Exact matches, amount differences and missing sides stay distinct."},
            {"label": "Interpretation", "text": "The signed gap is bank less ledger, treating an absent side as zero for the calculation. Absolute differences are exposure for investigation, not confirmed losses."},
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "report.json")
    args = parser.parse_args()
    data = report()
    args.output.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Verified journal balance and {data['views'][0]['metrics'][0]['value']} references; wrote {args.output.name}.")


if __name__ == "__main__":
    main()
