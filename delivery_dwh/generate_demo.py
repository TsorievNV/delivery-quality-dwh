import argparse
import csv
import random
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from .source import FIELDS


def generate_day(target: Path, day: date, order_count: int) -> None:
    rng = random.Random(day.toordinal())
    midnight = datetime.combine(day, time.min, timezone.utc)
    rows = []
    for number in range(1, order_count + 1):
        created = midnight + timedelta(minutes=rng.randrange(1440))
        promised = created + timedelta(days=rng.randint(1, 4))
        city = rng.choice(("Москва", "Казань", "Екатеринбург"))
        method = rng.choice(("courier", "pickup"))
        status = rng.choices(("delivered", "in_transit", "cancelled"), (84, 10, 6))[0]
        delivered = ""
        if status == "delivered":
            late = rng.random() < (0.23 if method == "courier" else 0.12)
            offset = rng.randint(5, 360) if late else -rng.randint(0, 720)
            delivered = (promised + timedelta(minutes=offset)).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows.append([
            f"{day:%Y%m%d}-{number:06d}", created.strftime("%Y-%m-%dT%H:%M:%SZ"),
            promised.strftime("%Y-%m-%dT%H:%M:%SZ"), delivered, city, method, status,
            str(rng.randint(100, 20_000) * 100),
        ])

    duplicate = rows[0].copy()
    conflict = rows[0].copy()
    conflict[7] = str(int(conflict[7]) + 100)
    bad_amount = rows[-1].copy()
    bad_amount[0], bad_amount[7] = f"{day:%Y%m%d}-bad-amount", "-1"
    bad_date = rows[-1].copy()
    bad_date[0], bad_date[2] = f"{day:%Y%m%d}-bad-date", "2026-99-01"

    target.mkdir(parents=True, exist_ok=True)
    path = target / f"orders_{day.isoformat()}.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(FIELDS)
        writer.writerows(rows)
        writer.writerows((duplicate, conflict, bad_amount, bad_date))


def main() -> None:
    parser = argparse.ArgumentParser(description="Синтетические заказы за несколько дней")
    parser.add_argument("--start", type=date.fromisoformat, default=date(2026, 1, 15))
    parser.add_argument("--days", type=int, default=2)
    parser.add_argument("--orders", type=int, default=120)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    args = parser.parse_args()
    if args.days < 1 or args.orders < 1:
        parser.error("--days и --orders должны быть положительными")
    for offset in range(args.days):
        generate_day(args.data_dir, args.start + timedelta(days=offset), args.orders)


if __name__ == "__main__":
    main()
