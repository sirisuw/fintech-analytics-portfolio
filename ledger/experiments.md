# Ledger reconciliation experiments

## Objective

Reduce median reconciliation latency by at least 15% at 46,400 synthetic references. Preserve every returned row and its order, including the cutoff, status, and integer-cent amounts. Check the original 232-reference fixture as well. Stop after reaching the target or testing three hypotheses.

## Reproduce

Run from the repository root with Python 3.11+ and SQLite 3.37+. The benchmark uses the standard library and loads the original SQL from commit `210af01`. It replicates the portfolio's fictional fixture with distinct references in an in-memory database. Times include SQL execution and conversion of all returned rows to dictionaries. Seeding, warmup, and equality checks are outside the timed interval. The benchmark warms each query once and alternates which one runs first.

```powershell
python ledger/benchmark_reconciliation.py --baseline-ref 210af01 --explain
python ledger/benchmark_reconciliation.py --baseline-ref 210af01 --copies 1 --runs 31
python -m unittest discover -s ledger -v
python build.py
```

For routine Codex attempts, run `python ledger/benchmark_reconciliation.py --baseline-ref 210af01 --brief`. It runs the same checks and prints one line with the row count, paired medians, and exact-row verification.

## Results

Measured locally on Windows with Python 3.12.7 and SQLite 3.45.3. Each baseline and candidate pair ran in the same process. The initial baseline-only run measured 294.24 ms at 46,400 references. Timings vary by machine and run.

| Attempt | Hypothesis and result | Paired medians | Decision |
| --- | --- | --- | --- |
| 1 | Marking `ledger_refs` as `NOT MATERIALIZED` might avoid temporary work. SQLite still materialized it and chose the same plan. | 282.26 ms → 287.87 ms at 46,400 references. 2.0% slower. | Discard. Exact ordered rows agreed at four cutoffs. |
| 2 | Emit captures with a left join, then add bank-only references with `UNION ALL`. The plan dropped the materialized ledger CTE, its automatic lookup index, and the temporary tree for deduplicating reference keys. It still sorts the final output. | 287.42 ms → 239.24 ms at 46,400 references. 16.8% lower. On the 232-reference fixture, 1.27 ms → 1.01 ms. | Keep. Exact ordered rows agreed at four cutoffs on both fixtures. |

The final repeat at 46,400 references measured 187.85 ms → 141.96 ms, a 24.4% reduction. Both paired runs exceeded the 15% target, so the loop stopped after attempt 2.

The row comparisons cover an empty result, the first posting date, a midmonth cutoff, and the end-of-month snapshot. All six ledger tests passed, including the case where a bank settlement appears before its matching capture. The full portfolio build passed. The benchmark measures synthetic reconciliation latency in memory. It excludes HTTP and disk I/O.

## Reuse in Codex

Start a new Codex goal in this repository and adapt the target and attempt limit to the next workload. Use this log to avoid repeating discarded ideas.

> /goal Improve [operation] by [target] on [fixture]. Inspect the plan once, then test one hypothesis at a time using the brief benchmark. Log each change, result, and keep-or-discard decision in `ledger/experiments.md`. Stop at the target or after [limit] attempts. Run the relevant regressions.
