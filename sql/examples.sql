-- Операционный отчёт: сколько заказов доставили вовремя по городам.
SELECT batch_date, city, delivery_type, delivered_count, late_count,
       round(100 * on_time_rate, 2) AS on_time_pct
FROM mart.delivery_daily
ORDER BY batch_date, city, delivery_type;

-- Динамика к предыдущему доступному дню. Если данных о доставке нет,
-- разница долей остаётся NULL.
SELECT batch_date, city, delivery_type,
       round(100 * on_time_rate, 2) AS on_time_pct,
       round(100 * (on_time_rate - lag(on_time_rate) OVER delivery_segment), 2)
           AS change_pp
FROM mart.delivery_daily
WINDOW delivery_segment AS (PARTITION BY city, delivery_type ORDER BY batch_date)
ORDER BY city, delivery_type, batch_date;

-- Почему часть заказов не попала в витрину.
SELECT batch_date, reject_reason, count(*) AS rejected_rows
FROM raw.order_rows
WHERE reject_reason IS NOT NULL
GROUP BY batch_date, reject_reason
ORDER BY batch_date, reject_reason;
