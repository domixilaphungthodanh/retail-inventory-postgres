-- Aggregate actuals for exactly fourteen days. A recorded zero still counts.
CREATE OR REPLACE VIEW forecast_evaluation AS
SELECT r.dataset_id, r.run_id, r.created_at, r.model, r.config, r.origin_date,
       r.origin_date - 1 AS cutoff_date, r.origin_date + 13 AS target_end,
       f.store, f.sku, f.forecast_units, a.observed_days,
       CASE WHEN a.observed_days = 14 THEN a.units END AS actual_units,
       CASE WHEN a.observed_days = 14 THEN f.forecast_units - a.units END AS error_units
FROM forecast_runs r
JOIN demand_forecasts f USING (run_id, dataset_id)
CROSS JOIN LATERAL (
    SELECT count(*) AS observed_days, sum(s.units) AS units
    FROM sales_daily s
    WHERE (s.dataset_id, s.store, s.sku) = (r.dataset_id, f.store, f.sku)
      AND s.sale_date >= r.origin_date AND s.sale_date < r.origin_date + 14
) a;

-- An order that arrives today is already in on_hand. Today's proposed order
-- becomes part of the pipeline only after this decision.
CREATE OR REPLACE VIEW replenishment_report AS
SELECT i.dataset_id, i.simulation_id, i.review_run_id AS run_id, e.created_at, e.model,
       i.store, i.sku, i.day AS review_date, e.cutoff_date, e.target_end,
       e.forecast_units, i.buffer_units, i.opening + i.received AS on_hand,
       pending.units AS in_transit,
       greatest(0, ceil(e.forecast_units + i.buffer_units)::bigint -
                   (i.opening + i.received) - pending.units) AS recommended_units,
       coalesce(today.units, 0) AS simulated_order_units
FROM inventory_daily i
JOIN forecast_evaluation e
  ON (e.run_id, e.dataset_id, e.store, e.sku, e.origin_date)
   = (i.review_run_id, i.dataset_id, i.store, i.sku, i.day)
CROSS JOIN LATERAL (
    SELECT coalesce(sum(o.units), 0) AS units
    FROM simulated_orders o
    WHERE (o.simulation_id, o.store, o.sku) = (i.simulation_id, i.store, i.sku)
      AND o.ordered_on < i.day AND o.arrival_on > i.day
) pending
LEFT JOIN simulated_orders today
  ON (today.simulation_id, today.store, today.sku, today.ordered_on)
   = (i.simulation_id, i.store, i.sku, i.day);
