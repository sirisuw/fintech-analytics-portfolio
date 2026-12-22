"""SQLite-backed payment captures and a read-only bank reconciliation."""
from datetime import date
from pathlib import Path
import re
import sqlite3


ROOT = Path(__file__).resolve().parent
SCHEMA = (ROOT / "schema.sql").read_text(encoding="utf-8")
RECONCILIATION = (ROOT / "reconciliation.sql").read_text(encoding="utf-8")
PAYMENT_FIELDS = {"reference", "posted_date", "amount_cents"}
REFERENCE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
KEY = re.compile(r"[!-~]{1,128}")


class LedgerError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def connect(database):
    connection = sqlite3.connect(database, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize(connection):
    connection.executescript(SCHEMA)


def require_date(value):
    try:
        if type(value) is str and date.fromisoformat(value).isoformat() == value:
            return value
    except ValueError:
        pass
    raise LedgerError(400, "Expected a calendar date in YYYY-MM-DD format.")


def validate_capture(payload, key):
    if not isinstance(payload, dict) or payload.keys() != PAYMENT_FIELDS:
        raise LedgerError(400, "Provide reference, posted_date, and amount_cents.")
    if not isinstance(key, str) or not KEY.fullmatch(key):
        raise LedgerError(400, "Send an Idempotency-Key of 1 to 128 printable non-space characters.")
    reference = payload["reference"]
    if not isinstance(reference, str) or not REFERENCE.fullmatch(reference):
        raise LedgerError(400, "Reference must be 1 to 64 letters, digits, or ._- characters and start with a letter or digit.")
    require_date(payload["posted_date"])
    amount = payload["amount_cents"]
    if type(amount) is not int or not 1 <= amount <= 100_000_000:
        raise LedgerError(400, "Amount must be a positive integer in cents, at most 100000000.")


def capture(connection, payload, key):
    """Return (payment, replayed). Serialize writers before inspecting the key."""
    validate_capture(payload, key)
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        prior = connection.execute(
            """SELECT p.* FROM idempotency AS i
               JOIN payments AS p USING (payment_id) WHERE i.request_key = ?""",
            (key,),
        ).fetchone()
        if prior is not None:
            if any(prior[field] != payload[field] for field in PAYMENT_FIELDS):
                raise LedgerError(409, "This idempotency key was used for a different payment.")
            return dict(prior), True
        existing = connection.execute(
            "SELECT 1 FROM payments WHERE reference = ?", (payload["reference"],)
        ).fetchone()
        if existing:
            raise LedgerError(409, "This payment reference already exists.")
        inserted = connection.execute(
            """INSERT INTO payments (reference, posted_date, amount_cents)
               VALUES (:reference, :posted_date, :amount_cents) RETURNING *""",
            payload,
        ).fetchone()
        connection.execute(
            "INSERT INTO idempotency (request_key, payment_id) VALUES (?, ?)",
            (key, inserted["payment_id"]),
        )
        return dict(inserted), False


def reconcile(connection, as_of):
    return [
        dict(row)
        for row in connection.execute(RECONCILIATION, {"as_of": require_date(as_of)})
    ]
