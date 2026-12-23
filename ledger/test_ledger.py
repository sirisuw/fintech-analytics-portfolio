"""Run the synthetic ledger regressions, including the actual localhost API."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from api import make_server
from build import report
from ledger import LedgerError, capture, connect, initialize, reconcile
from seed import seed


def payload(reference="TEST-100", amount_cents=4275):
    return {"reference": reference, "posted_date": "2026-01-20", "amount_cents": amount_cents}


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.db = connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)

    def test_replay_conflict_and_balanced_entries(self):
        original, replayed = capture(self.db, payload(), "example")
        self.assertFalse(replayed)
        self.assertEqual(capture(self.db, payload(), "example"), (original, True))
        with self.assertRaises(LedgerError) as error:
            capture(self.db, payload(amount_cents=100), "example")
        self.assertEqual(error.exception.status, 409)
        with self.assertRaises(LedgerError) as error:
            capture(self.db, payload(), "second-key")
        self.assertEqual(error.exception.status, 409)
        self.assertEqual(tuple(self.db.execute(
            "SELECT count(*), sum(debit_cents), sum(credit_cents) FROM journal_lines"
        ).fetchone()), (2, 4275, 4275))
        self.assertEqual(self.db.execute("SELECT count(*) FROM idempotency").fetchone()[0], 1)

    def test_failed_entry_rolls_back_payment_and_key(self):
        self.db.execute(
            """CREATE TRIGGER reject_credit BEFORE INSERT ON journal_lines
               WHEN NEW.credit_cents > 0 BEGIN SELECT RAISE(ABORT, 'test failure'); END"""
        )
        with self.assertRaises(sqlite3.IntegrityError):
            capture(self.db, payload(), "check-rollback")
        for table in ("payments", "journal_lines", "idempotency"):
            self.assertEqual(self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)
        self.db.execute("DROP TRIGGER reject_credit")
        self.assertFalse(capture(self.db, payload(), "check-rollback")[1])

    def test_invalid_dates_and_non_integer_amounts(self):
        for bad in (False, 1.5, 0, 100_000_001):
            with self.subTest(amount=bad), self.assertRaises(LedgerError):
                capture(self.db, payload(amount_cents=bad), "amount")
        with self.assertRaises(LedgerError):
            capture(self.db, {**payload(), "posted_date": "2026-01-32"}, "date")
        self.assertEqual(self.db.execute("SELECT count(*) FROM payments").fetchone()[0], 0)

    def test_reconciliation_uses_dates_from_both_sides(self):
        seed(self.db)
        as_of = "2026-01-05"
        january_5 = reconcile(self.db, as_of)
        self.assertTrue(january_5)
        for row in january_5:
            self.assertEqual(row["posted_date"], as_of)
            self.assertIsNone(row["settled_date"])
            self.assertEqual(row["status"], "missing_bank")
        self.assertEqual(reconcile(self.db, "2026-01-04"), [])
        counts = report()["views"][0]["chart"]["rows"]
        self.assertEqual([row["value"] for row in counts], [206, 13, 8, 5])

    def test_reconciliation_keeps_settlement_before_matching_capture(self):
        capture(self.db, payload(), "later-capture")
        self.db.execute(
            "INSERT INTO bank_settlements VALUES (?, ?, ?)",
            ("TEST-100", "2026-01-19", 4275),
        )
        early, = reconcile(self.db, "2026-01-19")
        self.assertEqual((early["status"], early["ledger_cents"], early["gap_cents"]),
                         ("missing_ledger", None, 4275))
        matched, = reconcile(self.db, "2026-01-20")
        self.assertEqual((matched["status"], matched["ledger_cents"], matched["gap_cents"]),
                         ("matched", 4275, 0))


class ApiTests(unittest.TestCase):
    def test_parallel_replay_and_http_endpoints(self):
        with TemporaryDirectory() as temp:
            db = Path(temp) / "ledger.sqlite3"
            with closing(connect(db)) as connection:
                seed(connection)
            with make_server(db, 0) as server:
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()

                def request(path, body=None, key="http-demo"):
                    headers = {}
                    data = None
                    if body is not None:
                        headers = {"Content-Type": "application/json", "Idempotency-Key": key}
                        data = json.dumps(body).encode()
                    url = f"http://127.0.0.1:{server.server_port}{path}"
                    try:
                        with urlopen(Request(url, data=data, headers=headers), timeout=8) as result:
                            return result.status, json.load(result)
                    except HTTPError as error:
                        with error:
                            return error.code, json.load(error)

                try:
                    self.assertEqual(request("/health")[0], 200)
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        responses = list(pool.map(lambda _: request("/payments", payload()), range(2)))
                    self.assertEqual(sorted(status for status, _ in responses), [200, 201])
                    self.assertEqual(responses[0][1]["payment"], responses[1][1]["payment"])
                    self.assertEqual(request("/payments", payload(amount_cents=150))[0], 409)
                    status, record = request("/payments/TEST-100")
                    self.assertEqual(status, 200)
                    self.assertEqual(sum(line["debit_cents"] for line in record["journal"]), 4275)
                    self.assertEqual(sum(line["credit_cents"] for line in record["journal"]), 4275)
                    status, snapshot = request("/reconciliation?as_of=2026-01-31")
                    self.assertEqual(status, 200)
                    self.assertEqual(snapshot["counts"]["missing_bank"], 9)
                    self.assertEqual(request("/reconciliation?as_of=invalid")[0], 400)
                finally:
                    server.shutdown()
                    thread.join(8)


if __name__ == "__main__":
    unittest.main(verbosity=2)
