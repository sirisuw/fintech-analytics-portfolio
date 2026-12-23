"""Benchmark ledger reconciliation on deterministic, in-memory fixtures."""
import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
from statistics import median
import subprocess
import sys
from time import perf_counter

import ledger
from seed import AS_OF, fixture


def populate(connection, copies):
    ledger.initialize(connection)
    captures, settlements = fixture()
    with connection:
        connection.executemany(
            "INSERT INTO payments (reference, posted_date, amount_cents) VALUES (?, ?, ?)",
            ((f"{copy:06d}-{ref}", day, cents)
             for copy in range(copies) for ref, day, cents in captures),
        )
        connection.executemany(
            "INSERT INTO bank_settlements (reference, settled_date, amount_cents) VALUES (?, ?, ?)",
            ((f"{copy:06d}-{ref}", day, cents)
             for copy in range(copies) for ref, day, cents in settlements),
        )


def timed_reconcile(connection, sql):
    # Match reconcile() including complete row materialization.
    started = perf_counter()
    rows = [
        dict(row)
        for row in connection.execute(sql, {"as_of": ledger.require_date(AS_OF)})
    ]
    elapsed_ms = (perf_counter() - started) * 1000
    return elapsed_ms, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-ref", help="Git ref for the original reconciliation SQL")
    parser.add_argument("--copies", type=int, default=200)
    parser.add_argument("--runs", type=int, default=9)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--explain", action="store_true")
    output.add_argument("--brief", action="store_true", help="Print one comparison line")
    args = parser.parse_args()
    if args.copies < 1 or args.runs < 1:
        parser.error("--copies and --runs must be positive")
    if args.brief and not args.baseline_ref:
        parser.error("--brief requires --baseline-ref")

    queries = {"working tree": ledger.RECONCILIATION}
    if args.baseline_ref:
        baseline = subprocess.check_output(
            ["git", "show", f"{args.baseline_ref}:ledger/reconciliation.sql"],
            cwd=Path(__file__).resolve().parents[1], encoding="utf-8",
        )
        queries = {"baseline": baseline, **queries}

    names = list(queries)
    samples = {name: [] for name in names}
    with closing(ledger.connect(":memory:")) as connection:
        populate(connection, args.copies)
        expected = ledger.reconcile(connection, AS_OF)
        if not args.brief:
            print(f"Python {sys.version.split()[0]}, SQLite {sqlite3.sqlite_version}")
            print(f"{len(expected):,} reconciled references, {args.runs} timed runs per query")
        if args.baseline_ref:
            for cutoff in ("2026-01-04", "2026-01-05", "2026-01-15", AS_OF):
                original = [
                    dict(row)
                    for row in connection.execute(baseline, {"as_of": cutoff})
                ]
                if ledger.reconcile(connection, cutoff) != original:
                    raise AssertionError(f"Ordered reconciliation rows differ at {cutoff}")
            if not args.brief:
                print("Exact ordered rows agree at four cutoffs.")
        if args.explain:
            for name, sql in queries.items():
                print(f"{name} query plan")
                for row in connection.execute("EXPLAIN QUERY PLAN " + sql, {"as_of": AS_OF}):
                    print(f"  {row['detail']}")

        for sql in queries.values():
            timed_reconcile(connection, sql)
        for run in range(args.runs):
            order = names if run % 2 == 0 else reversed(names)
            for name in order:
                elapsed, rows = timed_reconcile(connection, queries[name])
                if rows != expected:
                    raise AssertionError(f"{name} produced different rows in run {run + 1}")
                samples[name].append(elapsed)

    if not args.brief:
        for name, values in samples.items():
            print(f"{name}: median {median(values):.2f} ms, range {min(values):.2f} to {max(values):.2f} ms")
    if args.baseline_ref:
        baseline_ms = median(samples["baseline"])
        candidate_ms = median(samples["working tree"])
        reduction = 1 - candidate_ms / baseline_ms
        if args.brief:
            print(f"{len(expected):,} refs | median {baseline_ms:.2f} -> {candidate_ms:.2f} ms "
                  f"| {reduction:+.1%} latency reduction | exact rows at 4 cutoffs")
        else:
            print(f"Median latency reduction: {reduction:.1%}")


if __name__ == "__main__":
    main()
