from dataclasses import astuple
from datetime import date
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from .source import read_batch, summarize


REFRESH_MART = Path(__file__).resolve().parents[1] / "sql" / "refresh_mart.sql"
LOCK_NAMESPACE = 750010

COUNT_ROWS = """
    SELECT
        (SELECT count(*) FROM raw.order_rows WHERE batch_date = %(day)s),
        (SELECT count(*) FROM raw.order_rows
            WHERE batch_date = %(day)s AND reject_reason IS NOT NULL),
        (SELECT count(*) FROM dwh.orders WHERE batch_date = %(day)s),
        (SELECT coalesce(sum(order_count), 0) FROM mart.delivery_daily
            WHERE batch_date = %(day)s)
"""


def load_batch(dsn: str, batch_date: date, path: Path) -> dict:
    digest, rows = read_batch(path, batch_date)
    summary = summarize(rows)
    refresh_sql = REFRESH_MART.read_text(encoding="utf-8")
    audit = {**summary, "day": batch_date, "digest": digest}

    with psycopg.connect(dsn, connect_timeout=5) as conn, conn.cursor() as cur:
        # Два запуска для одной даты не могут обновлять её одновременно.
        cur.execute("SELECT pg_advisory_xact_lock(%s, %s)", (LOCK_NAMESPACE, batch_date.toordinal()))
        cur.execute("DELETE FROM raw.order_rows WHERE batch_date = %s", (batch_date,))
        cur.execute("DELETE FROM dwh.orders WHERE batch_date = %s", (batch_date,))
        cur.execute("DELETE FROM mart.delivery_daily WHERE batch_date = %s", (batch_date,))

        with cur.copy("COPY raw.order_rows (batch_date, row_no, payload, reject_reason) FROM STDIN") as copy:
            for row in rows:
                copy.write_row((batch_date, row.row_no, Jsonb(row.payload), row.reject_reason))

        with cur.copy("""
            COPY dwh.orders (batch_date, order_id, order_created_at, promised_at,
                delivered_at, city, delivery_type, status, amount_kopecks) FROM STDIN
        """) as copy:
            for row in rows:
                if row.order is not None:
                    copy.write_row((batch_date, *astuple(row.order)))

        cur.execute(refresh_sql, (batch_date,))
        cur.execute(COUNT_ROWS, {"day": batch_date})
        expected = (
            summary["input_rows"], summary["rejected_rows"],
            summary["accepted_rows"], summary["accepted_rows"],
        )
        actual = cur.fetchone()
        if actual != expected:
            raise RuntimeError(f"Расхождение в числе строк: ожидалось {expected}, получено {actual}")

        cur.execute("""
            INSERT INTO audit.batch_loads (
                batch_date, source_sha256, input_rows, accepted_rows, rejected_rows, reject_counts
            ) VALUES (
                %(day)s, %(digest)s, %(input_rows)s, %(accepted_rows)s, %(rejected_rows)s, %(reject_counts)s
            )
            ON CONFLICT (batch_date) DO UPDATE SET
                source_sha256 = excluded.source_sha256,
                input_rows = excluded.input_rows,
                accepted_rows = excluded.accepted_rows,
                rejected_rows = excluded.rejected_rows,
                reject_counts = excluded.reject_counts,
                loaded_at = clock_timestamp()
        """, {**audit, "reject_counts": Jsonb(summary["reject_counts"])})

    return {"batch_date": batch_date.isoformat(), "sha256": digest, **summary}


def verify_batch(dsn: str, receipt: dict) -> None:
    batch_date = date.fromisoformat(receipt["batch_date"])
    with psycopg.connect(dsn, connect_timeout=5) as conn, conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock_shared(%s, %s)", (LOCK_NAMESPACE, batch_date.toordinal()))
        cur.execute("""
            SELECT source_sha256, input_rows, accepted_rows, rejected_rows, reject_counts
            FROM audit.batch_loads WHERE batch_date = %s
        """, (batch_date,))
        expected = tuple(receipt[key] for key in (
            "sha256", "input_rows", "accepted_rows", "rejected_rows", "reject_counts",
        ))
        if cur.fetchone() != expected:
            raise RuntimeError(f"Запись аудита за {batch_date} не совпадает с результатом загрузки")

        cur.execute(COUNT_ROWS, {"day": batch_date})
        counts = (
            receipt["input_rows"], receipt["rejected_rows"],
            receipt["accepted_rows"], receipt["accepted_rows"],
        )
        if cur.fetchone() != counts:
            raise RuntimeError(f"Проверка числа строк за {batch_date} не прошла")
