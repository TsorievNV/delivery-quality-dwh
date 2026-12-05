CREATE SCHEMA raw;
CREATE SCHEMA dwh;
CREATE SCHEMA mart;
CREATE SCHEMA audit;

CREATE TABLE raw.order_rows (
    batch_date date NOT NULL,
    row_no integer NOT NULL CHECK (row_no >= 2),
    payload jsonb NOT NULL,
    reject_reason text,
    PRIMARY KEY (batch_date, row_no)
);

CREATE TABLE dwh.orders (
    batch_date date NOT NULL,
    order_id text NOT NULL,
    order_created_at timestamptz NOT NULL,
    promised_at timestamptz NOT NULL,
    delivered_at timestamptz,
    city text NOT NULL CHECK (city <> ''),
    delivery_type text NOT NULL CHECK (delivery_type IN ('courier', 'pickup')),
    status text NOT NULL CHECK (status IN ('delivered', 'in_transit', 'cancelled')),
    amount_kopecks bigint NOT NULL CHECK (amount_kopecks BETWEEN 0 AND 100000000),
    PRIMARY KEY (batch_date, order_id),
    UNIQUE (order_id),
    CHECK ((order_created_at AT TIME ZONE 'UTC')::date = batch_date),
    CHECK (promised_at >= order_created_at),
    CHECK (delivered_at IS NULL OR delivered_at >= order_created_at),
    CHECK ((status = 'delivered') = (delivered_at IS NOT NULL))
);

CREATE TABLE mart.delivery_daily (
    batch_date date NOT NULL,
    city text NOT NULL,
    delivery_type text NOT NULL,
    order_count bigint NOT NULL CHECK (order_count > 0),
    delivered_count bigint NOT NULL CHECK (delivered_count BETWEEN 0 AND order_count),
    on_time_count bigint NOT NULL CHECK (on_time_count BETWEEN 0 AND delivered_count),
    late_count bigint NOT NULL CHECK (late_count >= 0),
    cancelled_count bigint NOT NULL CHECK (cancelled_count BETWEEN 0 AND order_count - delivered_count),
    delivered_amount_kopecks bigint NOT NULL CHECK (delivered_amount_kopecks >= 0),
    on_time_rate numeric(7, 6) GENERATED ALWAYS AS (
        round(on_time_count::numeric / nullif(delivered_count, 0), 6)
    ) STORED,
    PRIMARY KEY (batch_date, city, delivery_type),
    CHECK (on_time_count + late_count = delivered_count)
);

CREATE TABLE audit.batch_loads (
    batch_date date PRIMARY KEY,
    source_sha256 text NOT NULL CHECK (length(source_sha256) = 64),
    input_rows integer NOT NULL CHECK (input_rows > 0),
    accepted_rows integer NOT NULL CHECK (accepted_rows > 0),
    rejected_rows integer NOT NULL CHECK (rejected_rows >= 0),
    reject_counts jsonb NOT NULL,
    loaded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (input_rows = accepted_rows + rejected_rows)
);
