-- Scope the independent reference lists to a common snapshot date.
-- A reference stays visible whether it appears on one or both sides.
WITH ledger_refs AS (
    SELECT p.reference, p.posted_date, j.debit_cents AS ledger_cents
    FROM payments AS p
    JOIN journal_lines AS j USING (payment_id)
    WHERE j.account = 'payment_clearing' AND p.posted_date <= :as_of
), bank_refs AS (
    SELECT reference, settled_date, amount_cents AS bank_cents
    FROM bank_settlements
    WHERE settled_date <= :as_of
), reference_keys AS (
    SELECT reference FROM ledger_refs
    UNION
    SELECT reference FROM bank_refs
)
SELECT k.reference,
       l.posted_date,
       b.settled_date,
       coalesce(b.settled_date, l.posted_date) AS effective_date,
       l.ledger_cents,
       b.bank_cents,
       coalesce(b.bank_cents, 0) - coalesce(l.ledger_cents, 0) AS gap_cents,
       CASE
           WHEN l.reference IS NULL THEN 'missing_ledger'
           WHEN b.reference IS NULL THEN 'missing_bank'
           WHEN l.ledger_cents = b.bank_cents THEN 'matched'
           ELSE 'amount_mismatch'
       END AS status
FROM reference_keys AS k
LEFT JOIN ledger_refs AS l USING (reference)
LEFT JOIN bank_refs AS b USING (reference)
ORDER BY k.reference;
