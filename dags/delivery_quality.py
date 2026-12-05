import logging
import os
from datetime import date, timedelta
from pathlib import Path

from airflow.exceptions import AirflowFailException
from airflow.sdk import Param, dag, get_current_context, task

from delivery_dwh.warehouse import load_batch, verify_batch


LOG = logging.getLogger(__name__)


@dag(
    dag_id="delivery_quality",
    schedule=None,
    catchup=False,
    max_active_runs=1,
    params={"batch_date": Param("2026-01-15", type="string", format="date")},
    tags=["dwh", "delivery"],
)
def delivery_quality():
    @task
    def resolve_input() -> dict:
        batch_date = date.fromisoformat(get_current_context()["params"]["batch_date"])
        source = Path(os.environ["DELIVERY_DWH_DATA"]) / f"orders_{batch_date.isoformat()}.csv"
        if not source.is_file():
            raise AirflowFailException(f"Файл за {batch_date} не найден: {source}")
        return {"batch_date": batch_date.isoformat(), "path": str(source)}

    @task(retries=2, retry_delay=timedelta(seconds=30))
    def load_day(batch: dict) -> dict:
        receipt = load_batch(
            os.environ["DELIVERY_DWH_DSN"], date.fromisoformat(batch["batch_date"]), Path(batch["path"])
        )
        if receipt["rejected_rows"]:
            LOG.warning("Отклонено строк: %s. Причины: %s", receipt["rejected_rows"], receipt["reject_counts"])
        return receipt

    @task
    def check_counts(receipt: dict) -> None:
        verify_batch(os.environ["DELIVERY_DWH_DSN"], receipt)
        LOG.info("За %s загружено %s заказов", receipt["batch_date"], receipt["accepted_rows"])

    check_counts(load_day(resolve_input()))


delivery_quality()
