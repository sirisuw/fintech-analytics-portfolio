PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS payments (
    payment_id INTEGER PRIMARY KEY,
    reference TEXT NOT NULL UNIQUE,
    posted_date TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents BETWEEN 1 AND 100000000)
) STRICT;

CREATE TABLE IF NOT EXISTS journal_lines (
    payment_id INTEGER NOT NULL REFERENCES payments (payment_id),
    account TEXT NOT NULL,
    debit_cents INTEGER NOT NULL DEFAULT 0 CHECK (debit_cents >= 0),
    credit_cents INTEGER NOT NULL DEFAULT 0 CHECK (credit_cents >= 0),
    PRIMARY KEY (payment_id, account),
    CHECK (
        (account = 'payment_clearing' AND debit_cents > 0 AND credit_cents = 0)
        OR (account = 'merchant_payable' AND credit_cents > 0 AND debit_cents = 0)
    )
) STRICT;

CREATE TABLE IF NOT EXISTS idempotency (
    request_key TEXT PRIMARY KEY NOT NULL,
    payment_id INTEGER NOT NULL UNIQUE REFERENCES payments (payment_id)
) STRICT;

CREATE TABLE IF NOT EXISTS bank_settlements (
    reference TEXT PRIMARY KEY NOT NULL,
    settled_date TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents BETWEEN 1 AND 100000000)
) STRICT;

-- Each accepted capture produces an asset debit and a matching liability credit.
CREATE TRIGGER IF NOT EXISTS post_capture
AFTER INSERT ON payments
BEGIN
    INSERT INTO journal_lines (payment_id, account, debit_cents, credit_cents)
    VALUES (NEW.payment_id, 'payment_clearing', NEW.amount_cents, 0),
           (NEW.payment_id, 'merchant_payable', 0, NEW.amount_cents);
END;
