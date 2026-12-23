# Payments Ledger API

[Open the payments ledger demo](https://sirisuw.github.io/fintech-analytics-portfolio/#ledger)

A local API and BI case study for reconciling a merchant payment capture journal with a bank settlement extract. All records use fictional USD amounts.

**January 31, 2026 snapshot.** Of 232 unique references, 206 matched and 26 need review. The review queue has 13 amount mismatches, eight ledger captures with no bank record, and five bank rows with no ledger capture. A record absent at this cutoff can reflect timing. The dashboard’s absolute gap is the sum of absolute row-level differences, not a confirmed loss.

[Posting schema](schema.sql) · [Reconciliation SQL](reconciliation.sql) · [API](api.py)

## Build and test

Run these commands from this folder with Python 3.11 or later and SQLite 3.37 or later. The project uses the Python standard library.

~~~powershell
python build.py
python -m unittest -v
~~~

The build creates report.json from an in-memory SQLite database. It checks the two journal lines for each capture, compares every reconciled reference and amount against the original fixture lists, and verifies the signed difference. The tests cover HTTP replay, conflicting keys, rollback, balance, and cutoff behavior.

See [the reconciliation experiment log](experiments.md) for the benchmark commands, results, and a reusable Codex goal.

## Run the local API

~~~powershell
python seed.py
python api.py
~~~

With the API running at http://127.0.0.1:8764, run the following in a second terminal.

~~~powershell
$payment = @{ reference = 'LOCAL-001'; posted_date = '2026-01-29'; amount_cents = 4275 } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8764/payments' -ContentType 'application/json' -Headers @{ 'Idempotency-Key' = 'sample-retry-01' } -Body $payment
Invoke-RestMethod 'http://127.0.0.1:8764/payments/LOCAL-001'
Invoke-RestMethod 'http://127.0.0.1:8764/reconciliation?as_of=2026-01-31'
~~~

| Endpoint | Behavior |
| --- | --- |
| POST /payments | Creates a capture and two journal lines in one transaction. A retry with the same key and inputs returns the same payment. Reusing the key for a different payload returns 409. |
| GET /payments/{reference} | Reads the payment and its debit and credit lines. |
| GET /reconciliation?as_of=YYYY-MM-DD | Returns status counts and matching details for the two source sets at the selected cutoff. |
| GET /health | Returns success for the running local API. |

A capture debits payment clearing and credits merchant payable by the same integer-cent amount. The bank extract is an independent staging table for reconciliation, and its rows do not post journal entries. The API demonstrates capture posting only and uses a single currency. It has no payment processor connection or bank credentials. The dashboard is a static snapshot, and posting to the local API does not change the static fixture report.
