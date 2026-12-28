"""Load the M5 snapshot, forecast from PostgreSQL and export audit reports."""
import argparse
from contextlib import closing
import csv
from io import StringIO
import json
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import math
from pathlib import Path

import numpy as np
import pandas as pd
from pg8000 import dbapi


def execute(connection, sql, params=()):
    cursor = connection.cursor()
    cursor.execute(sql, params)
    return cursor


def copy_rows(connection, sql, rows):
    stream = StringIO(newline="")
    csv.writer(stream, lineterminator="\n").writerows(rows)
    stream.seek(0)
    connection.cursor().execute(sql + " WITH (FORMAT CSV)", stream=stream)

ROOT = Path(__file__).resolve().parent
REPORTS = ROOT / "reports"
SOURCE = "https://zenodo.org/records/12636070"
HORIZON = 14
WINDOW = 182
CONFIG_VERSION = 1


def connect():
    config = dict(line.split("=", 1) for line in (ROOT / ".env").read_text().splitlines()
                  if line and not line.startswith("#"))
    return dbapi.connect(host="127.0.0.1", port=int(config.get("PG_PORT", "55432")),
                           database="inventory", user="inventory", password=config["PG_PASSWORD"],
                           timeout=5)


def query_frame(connection, sql, params=()):
    cursor = execute(connection, sql, params)
    return pd.DataFrame(cursor.fetchall(), columns=[column[0] for column in cursor.description])


def read_input(source):
    products_file = source / "data/products.csv"
    sales_file = source / "data/sales.csv"
    products = pd.read_csv(products_file, parse_dates=["first_positive"])
    sales = pd.read_csv(sales_file, parse_dates=["date"])
    if len(products) != 20 or products.store.nunique() != 1 or not products.sku.is_unique:
        raise ValueError("Expected 20 unique SKUs for one M5 store")
    if set(sales.sku) != set(products.sku) or sales.units.isna().any():
        raise ValueError("Missing SKU or sales")
    if (sales.units < 0).any() or (sales.units % 1 != 0).any():
        raise ValueError("Sales must be nonnegative integers")
    end = sales.date.max()
    for item in products.itertuples(index=False):
        dates = sales.loc[sales.sku == item.sku, "date"].sort_values()
        if not pd.DatetimeIndex(dates).equals(pd.date_range(item.first_positive, end)):
            raise ValueError(f"Unexpected gap, duplicate or launch date for {item.sku}")
    digest = sha256()
    for file in (products_file, sales_file):
        digest.update(sha256(file.read_bytes()).digest())
    return digest.hexdigest(), products, sales


def load_data(connection, dataset, products, sales):
    execute(connection, "INSERT INTO datasets VALUES (%s,%s) ON CONFLICT DO NOTHING", (dataset, SOURCE))
    count, units = execute(connection,
        "SELECT count(*), coalesce(sum(units),0) FROM sales_daily WHERE dataset_id=%s", (dataset,)
    ).fetchone()
    if count == 0:
        with closing(connection.cursor()) as cursor:
            cursor.executemany("INSERT INTO products VALUES (%s,%s,%s,%s,%s,%s)", [
                (dataset, row.store, row.sku, row.group, row.first_positive.date(), row.train_zero_share)
                for row in products.itertuples(index=False)
            ])
            store = products.store.iloc[0]
            copy_rows(connection, "COPY sales_daily (dataset_id,store,sku,sale_date,units) FROM STDIN",
                      ((dataset, store, row.sku, row.date.date(), int(row.units))
                       for row in sales.itertuples(index=False)))
        count, units = execute(connection,
            "SELECT count(*), sum(units) FROM sales_daily WHERE dataset_id=%s", (dataset,)
        ).fetchone()
    product_count = execute(connection,
        "SELECT count(*) FROM products WHERE dataset_id=%s", (dataset,)
    ).fetchone()[0]
    if (count, units, product_count) != (len(sales), int(sales.units.sum()), len(products)):
        raise ValueError("Loaded dataset differs from CSV counts")


def reference_module(directory):
    spec = spec_from_file_location("reference_forecasting", directory / "forecast.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def generate(connection, dataset, source, end):
    ref = reference_module(source)
    spec = pd.read_csv(source / "reports/selected_parameters.csv").set_index("model").parameter
    model_params = {
        "Seasonal naive": None,
        "Moving average": int(spec["Moving average"]),
        "Croston": float(spec["Croston"]),
    }
    model_configs = {name: json.dumps({"version": CONFIG_VERSION, "horizon_days": HORIZON,
                               "parameter": param}) for name, param in model_params.items()}
    start = end - pd.Timedelta(days=WINDOW - 1)
    origin_dates = pd.date_range(start, end, freq=f"{ref.REVIEW}D")
    predictions, run_ids = {}, {}
    for origin in origin_dates:
        history = query_frame(connection, """
            SELECT store, sku, units FROM sales_daily
            WHERE dataset_id=%s AND sale_date < %s
            ORDER BY store, sku, sale_date
        """, (dataset, origin.date()))
        group = history.groupby(["store", "sku"]).units
        for model, parameter in model_params.items():
            config = model_configs[model]
            key = (dataset, model, config, origin.date())
            execute(connection, """
                INSERT INTO forecast_runs (dataset_id,model,config,origin_date)
                VALUES (%s,%s,%s::jsonb,%s) ON CONFLICT DO NOTHING
            """, key)
            run_id = execute(connection, """
                SELECT run_id FROM forecast_runs
                WHERE (dataset_id,model,config,origin_date) = (%s,%s,%s::jsonb,%s)
            """, key).fetchone()[0]
            run_ids[model, origin] = run_id
            rows = []
            for (store, sku), values in group:
                prediction = ref.forecast_total(values, model, parameter)
                predictions[model, store, sku, origin] = prediction
                rows.append((run_id, dataset, store, sku, prediction))
            connection.cursor().executemany(
                "INSERT INTO demand_forecasts VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                rows,
            )

    observed = query_frame(connection, """
        SELECT store, sku, sale_date, units FROM sales_daily
        WHERE dataset_id=%s ORDER BY store, sku, sale_date
    """, (dataset,))
    for model in model_params:
        config = json.dumps({"version": CONFIG_VERSION, "forecast": json.loads(model_configs[model]),
                        "review_days": ref.REVIEW, "lead_days": ref.LEAD, "buffer_fraction": .25})
        key = (dataset, model, config, start.date(), end.date())
        execute(connection, """
            INSERT INTO simulations (dataset_id,model,config,period_start,period_end)
            VALUES (%s,%s,%s::jsonb,%s,%s) ON CONFLICT DO NOTHING
        """, key)
        sim_id = execute(connection, """
            SELECT simulation_id FROM simulations
            WHERE (dataset_id,model,config,period_start,period_end) = (%s,%s,%s::jsonb,%s,%s)
        """, key).fetchone()[0]
        daily, orders = [], []
        for (store, sku), item in observed.groupby(["store", "sku"]):
            sales = item.set_index(pd.to_datetime(item.sale_date)).units
            rate = sales.loc[sales.index < start].tail(56).mean()
            buffer = math.ceil(.25 * HORIZON * rate)
            initial = math.ceil(ref.LEAD * rate) + buffer

            def predict(date):
                return predictions[model, store, sku, date]

            ledger = ref.simulate(sales.loc[start:], initial, buffer, predict)
            for row in ledger.itertuples(index=False):
                run_id = run_ids.get((model, row.date))
                daily.append((sim_id, dataset, store, sku, row.date.date(), run_id, row.opening,
                              row.received, row.demand, row.sold, row.closing, buffer))
                if row.ordered:
                    arrival = row.date + pd.Timedelta(days=ref.LEAD)
                    orders.append((sim_id, store, sku, row.date.date(), arrival.date(), row.ordered))
        existing = execute(connection,
            "SELECT count(*) FROM inventory_daily WHERE simulation_id=%s", (sim_id,)
        ).fetchone()[0]
        if existing == 0:
            copy_rows(connection, "COPY inventory_daily FROM STDIN", daily)
            copy_rows(connection, "COPY simulated_orders FROM STDIN", orders)
        elif existing != len(daily):
            raise ValueError("Incomplete previous simulation")
    return start


def export_and_verify(connection, dataset, source, start):
    forecasts = query_frame(connection, """
        SELECT * FROM forecast_evaluation WHERE dataset_id=%s
        ORDER BY model, origin_date, sku
    """, (dataset,))
    recommendations = query_frame(connection, """
        SELECT * FROM replenishment_report WHERE dataset_id=%s
        ORDER BY review_date, model, sku
    """, (dataset,))
    summary = query_frame(connection, """
        SELECT model, count(*) AS scored_forecasts, avg(abs(error_units)) AS mae_14d,
               avg(error_units) AS bias_14d
        FROM forecast_evaluation WHERE dataset_id=%s AND observed_days=14
        GROUP BY model ORDER BY mae_14d
    """, (dataset,))
    inventory = query_frame(connection, """
        SELECT s.model, i.sku, i.day, i.opening, i.received, i.demand, i.sold,
               i.demand-i.sold AS lost, i.closing, coalesce(o.units,0) AS ordered
        FROM inventory_daily i JOIN simulations s USING (simulation_id, dataset_id)
        LEFT JOIN simulated_orders o
          ON (o.simulation_id,o.store,o.sku,o.ordered_on) =
             (i.simulation_id,i.store,i.sku,i.day)
        WHERE i.dataset_id=%s ORDER BY s.model,i.sku,i.day
    """, (dataset,))
    previous = pd.read_csv(source / "reports/backtest.csv")
    full = forecasts.loc[forecasts.observed_days == 14].copy()
    incomplete = forecasts.loc[forecasts.observed_days < 14]
    assert len(incomplete) == 60 and incomplete.error_units.isna().all()
    full["origin"] = full.origin_date.astype(str)
    key = ["sku", "origin", "model"]
    actual = full.sort_values(key).reset_index(drop=True)
    expected = previous.sort_values(key).reset_index(drop=True)
    pd.testing.assert_frame_equal(actual[key], expected[key])
    np.testing.assert_allclose(actual.forecast_units, expected.forecast, atol=.00000051, rtol=0)
    np.testing.assert_array_equal(actual.actual_units, expected.actual)

    previous = pd.read_csv(source / "reports/inventory_daily.csv").rename(columns={"date": "day"})
    key = ["model", "sku", "day"]
    cols = ["opening", "received", "demand", "sold", "lost", "closing", "ordered"]
    inventory["day"] = inventory.day.astype(str)
    pd.testing.assert_frame_equal(inventory[key + cols].reset_index(drop=True),
                                  previous.sort_values(key)[key + cols].reset_index(drop=True),
                                  check_dtype=False)
    pd.testing.assert_frame_equal(recommendations[["recommended_units"]].rename(
        columns={"recommended_units": "simulated_order_units"}),
        recommendations[["simulated_order_units"]], check_dtype=False)
    assert len(recommendations) == len(forecasts) == 1560
    exact = execute(connection, """
        SELECT greatest(0, ceil(18.0 + 4)::integer - 9 - 5)
    """).fetchone()[0]
    assert exact == 8
    REPORTS.mkdir(exist_ok=True)
    tables = {"forecasts": forecasts, "recommendations": recommendations,
              "forecast_metrics": summary, "inventory_daily": inventory}
    for name, frame in tables.items():
        frame.to_csv(REPORTS / f"{name}.csv", index=False, float_format="%.6f")
    sample = recommendations.loc[(recommendations.review_date == start.date()) &
                                 (recommendations.model == "Croston"),
                                 ["sku", "forecast_units", "buffer_units", "on_hand",
                                  "in_transit", "recommended_units", "run_id"]]
    html = ('<!doctype html><html lang="vi"><meta charset="utf-8">'
            '<title>Dự báo và đề xuất nhập hàng</title><style>'
            'body{font:16px system-ui;color:#19354a;max-width:1000px;margin:40px auto;padding:0 20px}'
            'table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}'
            'th,td{text-align:left;padding:8px;border-bottom:1px solid #dbe4eb}'
            'th{background:#e8f3f1} h2{margin-top:36px}</style>'
            '<h1>Dự báo và đề xuất nhập hàng bằng PostgreSQL</h1>'
            '<p>Cửa hàng CA_1, 20 SKU. Doanh số quan sát từ M5 được dùng làm đầu vào '
            'cho mô phỏng tồn kho. Báo cáo trình bày kết quả hồi cứu.</p>'
            '<h2>Sai số dự báo tổng 14 ngày</h2>' + summary.round(3).to_html(index=False) +
            '<p>Chỉ tính MAE khi có đủ 14 bản ghi doanh số. Mốc 18/04/2016 có 7 ngày '
            'quan sát nên 60 dự báo tại mốc đó không được chấm.</p>'
            '<h2>Đề xuất nhập hàng tại mốc 26/10/2015 với Croston</h2>'
            '<p>Lượng nhập là phần thiếu so với mục tiêu sau khi cộng tồn sẵn và hàng '
            'đang về. Ví dụ mục tiêu 22, tồn 9 và đang về 5 cho 8 sản phẩm. '
            'Mã lần chạy cho phép truy lại mốc và cấu hình dự báo.</p>' +
            sample.round(2).to_html(index=False) + '</html>')
    (REPORTS / "inventory_report.html").write_text(html, encoding="utf-8")
    print(f"{len(full)} forecasts, {len(inventory)} inventory rows and {len(recommendations)} "
          "recommendations verified")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=ROOT.parent / "retail-inventory-forecasting")
    args = parser.parse_args()
    source = args.source.resolve()
    dataset, products, sales = read_input(source)
    with closing(connect()) as connection:
        execute(connection, "SELECT pg_advisory_xact_lock(52183)")
        for script in ("schema.sql", "views.sql"):
            execute(connection, (ROOT / "sql" / script).read_text(encoding="utf-8-sig"))
        load_data(connection, dataset, products, sales)
        start = generate(connection, dataset, source, sales.date.max())
        export_and_verify(connection, dataset, source, start)
        connection.commit()
    print(f"{len(products)} SKUs; {len(sales)} observed sales rows; dataset {dataset[:12]}")


if __name__ == "__main__":
    main()
