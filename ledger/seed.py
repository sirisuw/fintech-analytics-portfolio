"""Create a fixed fictional capture journal and an independent bank extract."""
import argparse
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from ledger import connect, initialize


AS_OF = "2026-01-31"
START = date(2026, 1, 5)
MATCHED, AMOUNT_MISMATCH, MISSING_BANK, MISSING_LEDGER = 206, 13, 8, 5


def fixture():
    captures, settlements = [], []
    for index in range(1, MATCHED + AMOUNT_MISMATCH + MISSING_BANK + MISSING_LEDGER + 1):
        reference = f"DEMO-{index:04d}"
        day = START + timedelta(days=index % 20)
        amount = 2300 + (index * 4621) % 82_000
        if index <= MATCHED + AMOUNT_MISMATCH + MISSING_BANK:
            captures.append((reference, day.isoformat(), amount))
        if index <= MATCHED + AMOUNT_MISMATCH or index > MATCHED + AMOUNT_MISMATCH + MISSING_BANK:
            if MATCHED < index <= MATCHED + AMOUNT_MISMATCH:
                delta = 100 + (index * 337) % 2000
                amount += delta if index % 2 else -delta
            settlements.append((reference, (day + timedelta(days=1)).isoformat(), amount))
    return captures, settlements


def seed(connection):
    initialize(connection)
    captures, settlements = fixture()
    with connection:
        connection.executemany(
            """INSERT INTO payments(reference, posted_date, amount_cents)
               VALUES (?, ?, ?) ON CONFLICT(reference) DO NOTHING""",
            captures,
        )
        connection.executemany(
            """INSERT INTO bank_settlements(reference, settled_date, amount_cents)
               VALUES (?, ?, ?) ON CONFLICT(reference) DO NOTHING""",
            settlements,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path(__file__).with_name("ledger.sqlite3"))
    args = parser.parse_args()
    with closing(connect(args.database)) as connection:
        seed(connection)
    print(f"Seeded fictional fixtures in {args.database}")


if __name__ == "__main__":
    main()
