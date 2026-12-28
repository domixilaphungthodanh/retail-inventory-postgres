CREATE TABLE IF NOT EXISTS datasets (
    dataset_id text PRIMARY KEY,
    source_url text NOT NULL,
    loaded_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS products (
    dataset_id text NOT NULL REFERENCES datasets,
    store text NOT NULL,
    sku text NOT NULL,
    demand_group text NOT NULL CHECK (demand_group IN ('regular', 'sparse')),
    first_sale date NOT NULL,
    train_zero_share double precision NOT NULL CHECK (train_zero_share BETWEEN 0 AND 1),
    PRIMARY KEY (dataset_id, store, sku)
);

CREATE TABLE IF NOT EXISTS sales_daily (
    dataset_id text NOT NULL,
    store text NOT NULL,
    sku text NOT NULL,
    sale_date date NOT NULL,
    units integer NOT NULL CHECK (units >= 0),
    PRIMARY KEY (dataset_id, store, sku, sale_date),
    FOREIGN KEY (dataset_id, store, sku) REFERENCES products
);

CREATE TABLE IF NOT EXISTS forecast_runs (
    run_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dataset_id text NOT NULL REFERENCES datasets,
    model text NOT NULL,
    config jsonb NOT NULL,
    origin_date date NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (dataset_id, model, config, origin_date),
    UNIQUE (run_id, dataset_id)
);

CREATE TABLE IF NOT EXISTS demand_forecasts (
    run_id bigint NOT NULL,
    dataset_id text NOT NULL,
    store text NOT NULL,
    sku text NOT NULL,
    forecast_units double precision NOT NULL CHECK (forecast_units >= 0 AND forecast_units < 'Infinity'::float8),
    PRIMARY KEY (run_id, store, sku),
    FOREIGN KEY (run_id, dataset_id) REFERENCES forecast_runs (run_id, dataset_id),
    FOREIGN KEY (dataset_id, store, sku) REFERENCES products
);

CREATE TABLE IF NOT EXISTS simulations (
    simulation_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dataset_id text NOT NULL REFERENCES datasets,
    model text NOT NULL,
    config jsonb NOT NULL,
    period_start date NOT NULL,
    period_end date NOT NULL CHECK (period_end >= period_start),
    UNIQUE (dataset_id, model, config, period_start, period_end),
    UNIQUE (simulation_id, dataset_id)
);

CREATE TABLE IF NOT EXISTS inventory_daily (
    simulation_id bigint NOT NULL,
    dataset_id text NOT NULL,
    store text NOT NULL,
    sku text NOT NULL,
    day date NOT NULL,
    review_run_id bigint,
    opening integer NOT NULL CHECK (opening >= 0),
    received integer NOT NULL CHECK (received >= 0),
    demand integer NOT NULL CHECK (demand >= 0),
    sold integer NOT NULL CHECK (sold BETWEEN 0 AND demand),
    closing integer NOT NULL CHECK (closing = opening + received - sold AND closing >= 0),
    buffer_units integer NOT NULL CHECK (buffer_units >= 0),
    PRIMARY KEY (simulation_id, store, sku, day),
    FOREIGN KEY (simulation_id, dataset_id) REFERENCES simulations (simulation_id, dataset_id),
    FOREIGN KEY (dataset_id, store, sku) REFERENCES products,
    FOREIGN KEY (review_run_id, dataset_id) REFERENCES forecast_runs (run_id, dataset_id),
    FOREIGN KEY (review_run_id, store, sku) REFERENCES demand_forecasts (run_id, store, sku)
);

CREATE TABLE IF NOT EXISTS simulated_orders (
    simulation_id bigint NOT NULL,
    store text NOT NULL,
    sku text NOT NULL,
    ordered_on date NOT NULL,
    arrival_on date NOT NULL CHECK (arrival_on > ordered_on),
    units integer NOT NULL CHECK (units > 0),
    PRIMARY KEY (simulation_id, store, sku, ordered_on),
    FOREIGN KEY (simulation_id, store, sku, ordered_on) REFERENCES inventory_daily
);
