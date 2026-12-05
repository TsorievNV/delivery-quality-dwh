import csv
import os
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path


@unittest.skipUnless(os.environ.get("DELIVERY_DWH_TEST_DSN"), "задайте DELIVERY_DWH_TEST_DSN")
class WarehouseTest(unittest.TestCase):
    def test_mart_replay_and_rollback(self):
        import psycopg
        from psycopg.errors import UniqueViolation

        from delivery_dwh.source import FIELDS
        from delivery_dwh.warehouse import load_batch, verify_batch

        dsn = os.environ["DELIVERY_DWH_TEST_DSN"]
        first_day = date(2090, 1, 15)
        second_day = date(2090, 1, 16)
        days = (first_day, second_day)

        with psycopg.connect(dsn) as conn:
            for table in ("raw.order_rows", "dwh.orders", "mart.delivery_daily", "audit.batch_loads"):
                present = conn.execute(
                    f"SELECT EXISTS (SELECT 1 FROM {table} WHERE batch_date IN (%s, %s))", days
                ).fetchone()[0]
                self.assertFalse(present, f"Тестовые даты уже заняты в {table}")

        def clean_test_rows():
            with psycopg.connect(dsn) as conn:
                for table in ("raw.order_rows", "dwh.orders", "mart.delivery_daily", "audit.batch_loads"):
                    conn.execute(f"DELETE FROM {table} WHERE batch_date IN (%s, %s)", days)

        self.addCleanup(clean_test_rows)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "batch.csv"

            def write_rows(rows):
                with path.open("w", encoding="utf-8", newline="") as handle:
                    csv.writer(handle).writerows([FIELDS, *rows])

            def get_mart(day):
                with psycopg.connect(dsn) as conn:
                    return conn.execute("""
                        SELECT order_count, delivered_count, on_time_count, late_count,
                               cancelled_count, on_time_rate
                        FROM mart.delivery_daily WHERE batch_date = %s
                    """, (day,)).fetchone()

            on_time = [
                "qa-20900115-1", "2090-01-15T07:00:00Z", "2090-01-17T12:00:00Z",
                "2090-01-17T12:00:00Z", "Москва", "courier", "delivered", "10000",
            ]
            late = on_time.copy()
            late[0], late[3] = "qa-20900115-2", "2090-01-17T12:01:00Z"
            cancelled = on_time.copy()
            cancelled[0], cancelled[3], cancelled[6] = "qa-20900115-3", "", "cancelled"
            write_rows([on_time, late, cancelled, on_time])
            first_receipt = load_batch(dsn, first_day, path)
            verify_batch(dsn, first_receipt)
            self.assertEqual(first_receipt["accepted_rows"], 3)
            self.assertEqual(first_receipt["rejected_rows"], 1)
            self.assertEqual(load_batch(dsn, first_day, path), first_receipt)
            self.assertEqual(get_mart(first_day), (3, 2, 1, 1, 1, Decimal("0.5")))

            second = cancelled.copy()
            second[0], second[1] = "qa-20900116-1", "2090-01-16T07:00:00Z"
            write_rows([second])
            verify_batch(dsn, load_batch(dsn, second_day, path))
            self.assertEqual(get_mart(second_day), (1, 0, 0, 0, 1, None))

            write_rows([late, cancelled])
            corrected = load_batch(dsn, first_day, path)
            self.assertEqual(get_mart(first_day), (2, 1, 0, 1, 1, Decimal("0")))

            conflict = on_time.copy()
            conflict[0] = second[0]
            write_rows([conflict])
            with self.assertRaises(UniqueViolation):
                load_batch(dsn, first_day, path)
            verify_batch(dsn, corrected)
            self.assertEqual(get_mart(first_day), (2, 1, 0, 1, 1, Decimal("0")))
            self.assertEqual(get_mart(second_day), (1, 0, 0, 0, 1, None))
