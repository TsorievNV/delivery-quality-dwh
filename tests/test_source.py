import csv
import tempfile
import unittest
from datetime import date
from pathlib import Path

from delivery_dwh.generate_demo import generate_day
from delivery_dwh.source import FIELDS, read_batch, summarize


class SourceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.day = date(2026, 1, 15)
        self.path = self.root / "orders_2026-01-15.csv"

    def test_demo_data_contains_expected_rejects(self):
        generate_day(self.root, self.day, 120)
        digest, rows = read_batch(self.path, self.day)
        self.assertEqual(len(digest), 64)
        self.assertEqual(summarize(rows), {
            "input_rows": 124,
            "accepted_rows": 120,
            "rejected_rows": 4,
            "reject_counts": {
                "conflicting_order_id": 1,
                "duplicate_order_id": 1,
                "invalid_amount": 1,
                "invalid_timestamp": 1,
            },
        })
        self.assertEqual(rows[0].order.order_id, "20260115-000001")

    def test_wrong_header_fails_file(self):
        self.path.write_text("wrong,header\n1,2\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Заголовок"):
            read_batch(self.path, self.day)

    def test_empty_batch_fails_file(self):
        self.path.write_text(",".join(FIELDS) + "\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "ни одного"):
            read_batch(self.path, self.day)

    def test_checks_date_status_and_row_shape(self):
        valid = [
            "o1", "2026-01-15T09:00:00Z", "2026-01-16T09:00:00Z",
            "", "Казань", "pickup", "in_transit", "40000",
        ]
        wrong_day = valid.copy()
        wrong_day[1] = "2026-01-14T09:00:00Z"
        missing_delivery = valid.copy()
        missing_delivery[6] = "delivered"

        with self.path.open("w", encoding="utf-8-sig", newline="") as handle:
            csv.writer(handle).writerows((FIELDS, valid, wrong_day, missing_delivery, ["broken"]))

        _, rows = read_batch(self.path, self.day)
        self.assertEqual([row.reject_reason for row in rows], [
            None, "wrong_batch_date", "inconsistent_delivery_status", "invalid_field_count",
        ])
