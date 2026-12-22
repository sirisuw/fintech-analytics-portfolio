"""Run the fictional payments ledger API on localhost."""
import argparse
from collections import Counter
from contextlib import closing
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
from urllib.parse import parse_qs, urlsplit

from ledger import LedgerError, capture, connect, initialize, reconcile


class LedgerHandler(BaseHTTPRequestHandler):
    def send_json(self, status, value):
        body = json.dumps(value, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def dispatch(self, action):
        try:
            with closing(connect(self.server.database)) as connection:
                status, response = action(connection)
        except LedgerError as error:
            status, response = error.status, {"error": str(error)}
        except sqlite3.OperationalError:
            status, response = 503, {"error": "Ledger database is temporarily unavailable."}
        self.send_json(status, response)

    def do_POST(self):
        if self.path != "/payments":
            self.send_json(404, {"error": "Unknown endpoint."})
            return
        self.dispatch(self.post_payment)

    def post_payment(self, connection):
        if self.headers.get_content_type() != "application/json":
            raise LedgerError(415, "Use Content-Type: application/json.")
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if size > 4096:
            raise LedgerError(413, "Request body exceeds 4096 bytes.")
        if size < 1:
            raise LedgerError(400, "Expected a JSON request body.")
        try:
            payload = json.loads(self.rfile.read(size))
        except (ValueError, RecursionError):
            raise LedgerError(400, "Could not read a JSON request body.") from None
        payment, replayed = capture(connection, payload, self.headers.get("Idempotency-Key"))
        return (200 if replayed else 201), {"payment": payment, "replayed": replayed}

    def do_GET(self):
        self.dispatch(self.get_result)

    def get_result(self, connection):
        url = urlsplit(self.path)
        if url.path == "/reconciliation":
            query = parse_qs(url.query, keep_blank_values=True)
            as_of, *extra = query.get("as_of", [date.today().isoformat()])
            if extra:
                raise LedgerError(400, "Supply at most one as_of date.")
            rows = reconcile(connection, as_of)
            return 200, {
                "as_of": as_of,
                "counts": dict(Counter(row["status"] for row in rows)),
                "rows": rows,
            }
        if url.path == "/health":
            return 200, {"status": "ok", "mode": "synthetic-local"}
        if url.path.startswith("/payments/"):
            reference = url.path.removeprefix("/payments/")
            row = connection.execute(
                "SELECT * FROM payments WHERE reference = ?", (reference,)
            ).fetchone()
            if row is not None:
                journal = connection.execute(
                    """SELECT account, debit_cents, credit_cents FROM journal_lines
                       WHERE payment_id = ? ORDER BY account""",
                    (row["payment_id"],),
                )
                return 200, {"payment": dict(row), "journal": [dict(line) for line in journal]}
            raise LedgerError(404, "Payment reference not found.")
        raise LedgerError(404, "Unknown endpoint.")


def make_server(database, port):
    with closing(connect(database)) as connection:
        initialize(connection)
    server = ThreadingHTTPServer(("127.0.0.1", port), LedgerHandler)
    server.database = database
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", default=Path(__file__).with_name("ledger.sqlite3"), type=Path)
    parser.add_argument("--port", default=8764, type=int)
    args = parser.parse_args()
    with make_server(args.database, args.port) as server:
        print(f"Ledger API: http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
