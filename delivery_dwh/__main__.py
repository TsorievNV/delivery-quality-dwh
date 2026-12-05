import argparse
import json
import os
from datetime import date
from pathlib import Path

from .source import read_batch, summarize


def main() -> None:
    parser = argparse.ArgumentParser(description="Проверка и загрузка заказов в витрину доставки")
    parser.add_argument("action", choices=("inspect", "load"))
    parser.add_argument("--date", required=True, type=date.fromisoformat)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    args = parser.parse_args()
    path = args.data_dir / f"orders_{args.date.isoformat()}.csv"

    if args.action == "inspect":
        digest, rows = read_batch(path, args.date)
        result = {"batch_date": args.date.isoformat(), "sha256": digest, **summarize(rows)}
    else:
        dsn = os.environ.get("DELIVERY_DWH_DSN")
        if not dsn:
            parser.error("задайте DELIVERY_DWH_DSN для подключения к PostgreSQL")
        from .warehouse import load_batch, verify_batch

        result = load_batch(dsn, args.date, path)
        verify_batch(dsn, result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
