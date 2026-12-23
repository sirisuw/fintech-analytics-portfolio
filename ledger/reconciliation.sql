-- Scope the independent reference lists to a common snapshot date.
-- A reference stays visible whether it appears on one or both sides.
WITH reconciled AS (
    SELECT p.reference, p.posted_date, b.settled_date,
           j.debit_cents AS ledger_cents, b.amount_cents AS bank_cents
    FROM payments AS p
    JOIN journal_lines AS j USING (payment_id)
    LEFT JOIN bank_settlements AS b
        ON b.reference = p.reference AND b.settled_date <= :as_of
    WHERE j.account = 'payment_clearing' AND p.posted_date <= :as_of

    UNION ALL

    -- Include bank references without a clearing line at this cutoff.
    SELECT b.reference, NULL, b.settled_date, NULL, b.amount_cents
    FROM bank_settlements AS b
    WHERE b.settled_date <= :as_of
      AND NOT EXISTS (
          SELECT 1
          FROM payments AS p
          JOIN journal_lines AS j USING (payment_id)
          WHERE p.reference = b.reference AND p.posted_date <= :as_of
            AND j.account = 'payment_clearing'
      )
)
SELECT reference,
       posted_date,
       settled_date,
       coalesce(settled_date, posted_date) AS effective_date,
       ledger_cents,
       bank_cents,
       coalesce(bank_cents, 0) - coalesce(ledger_cents, 0) AS gap_cents,
       CASE
           WHEN ledger_cents IS NULL THEN 'missing_ledger'
           WHEN bank_cents IS NULL THEN 'missing_bank'
           WHEN ledger_cents = bank_cents THEN 'matched'
           ELSE 'amount_mismatch'
       END AS status
FROM reconciled
ORDER BY reference;
