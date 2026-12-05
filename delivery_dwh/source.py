import csv
import hashlib
import io
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path


FIELDS = (
    "order_id", "order_created_at", "promised_at", "delivered_at",
    "city", "delivery_type", "status", "amount_kopecks",
)


@dataclass(frozen=True)
class Order:
    order_id: str
    order_created_at: datetime
    promised_at: datetime
    delivered_at: datetime | None
    city: str
    delivery_type: str
    status: str
    amount_kopecks: int


@dataclass(frozen=True)
class SourceRow:
    row_no: int
    payload: dict[str, str] | list[str]
    order: Order | None
    reject_reason: str | None


def parse_timestamp(value: str) -> datetime:
    timestamp = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    if timestamp.isoformat(timespec="seconds") + "Z" != value:
        raise ValueError("invalid_timestamp_format")
    return timestamp.replace(tzinfo=timezone.utc)


def parse_order(payload: dict[str, str], batch_date: date) -> Order:
    order_id = payload["order_id"].strip()
    city = payload["city"].strip()
    if not order_id or len(order_id) > 80 or not city or len(city) > 80:
        raise ValueError("invalid_order_id_or_city")

    status = payload["status"].strip()
    delivery_type = payload["delivery_type"].strip()
    if status not in {"delivered", "in_transit", "cancelled"}:
        raise ValueError("invalid_status")
    if delivery_type not in {"courier", "pickup"}:
        raise ValueError("invalid_delivery_type")

    try:
        amount = int(payload["amount_kopecks"])
    except ValueError as exc:
        raise ValueError("invalid_amount") from exc
    if not 0 <= amount <= 100_000_000:
        raise ValueError("invalid_amount")

    try:
        created = parse_timestamp(payload["order_created_at"])
        promised = parse_timestamp(payload["promised_at"])
        delivery = payload["delivered_at"]
        delivered = parse_timestamp(delivery) if delivery else None
    except ValueError as exc:
        raise ValueError("invalid_timestamp") from exc
    if created.date() != batch_date:
        raise ValueError("wrong_batch_date")
    if promised < created or (delivered is not None and delivered < created):
        raise ValueError("invalid_timestamp_sequence")
    if (status == "delivered") != (delivered is not None):
        raise ValueError("inconsistent_delivery_status")

    return Order(order_id, created, promised, delivered, city, delivery_type, status, amount)


def read_batch(path: Path, batch_date: date) -> tuple[str, list[SourceRow]]:
    content = path.read_bytes()
    if b"\x00" in content:
        raise ValueError("В CSV найден нулевой байт")
    reader = csv.reader(io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
    if tuple(next(reader, ())) != FIELDS:
        raise ValueError("Заголовок CSV не соответствует контракту")

    seen: dict[str, Order] = {}
    rows = []
    for row_no, values in enumerate(reader, start=2):
        if len(values) != len(FIELDS):
            rows.append(SourceRow(row_no, values, None, "invalid_field_count"))
            continue

        payload = dict(zip(FIELDS, values, strict=True))
        try:
            order = parse_order(payload, batch_date)
        except ValueError as exc:
            rows.append(SourceRow(row_no, payload, None, str(exc)))
            continue

        previous = seen.get(order.order_id)
        if previous is not None:
            reason = "duplicate_order_id" if previous == order else "conflicting_order_id"
            rows.append(SourceRow(row_no, payload, None, reason))
            continue

        seen[order.order_id] = order
        rows.append(SourceRow(row_no, payload, order, None))

    if not seen:
        raise ValueError("В пакете нет ни одного заказа, прошедшего проверки")
    return hashlib.sha256(content).hexdigest(), rows


def summarize(rows: list[SourceRow]) -> dict:
    reasons = Counter(row.reject_reason for row in rows if row.reject_reason is not None)
    rejected = sum(reasons.values())
    return {
        "input_rows": len(rows),
        "accepted_rows": len(rows) - rejected,
        "rejected_rows": rejected,
        "reject_counts": dict(sorted(reasons.items())),
    }
