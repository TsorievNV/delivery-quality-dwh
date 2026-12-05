INSERT INTO mart.delivery_daily (
    batch_date, city, delivery_type, order_count, delivered_count,
    on_time_count, late_count, cancelled_count, delivered_amount_kopecks
)
SELECT
    batch_date,
    city,
    delivery_type,
    count(*),
    count(*) FILTER (WHERE status = 'delivered'),
    count(*) FILTER (WHERE delivered_at <= promised_at),
    count(*) FILTER (WHERE delivered_at > promised_at),
    count(*) FILTER (WHERE status = 'cancelled'),
    coalesce(sum(amount_kopecks) FILTER (WHERE status = 'delivered'), 0)
FROM dwh.orders
WHERE batch_date = %s
GROUP BY batch_date, city, delivery_type;
