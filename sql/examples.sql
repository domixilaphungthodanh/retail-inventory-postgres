-- Đề xuất nhập hàng cho một mô hình và một ngày xem xét.
SELECT store, sku, model, review_date, cutoff_date, forecast_units, buffer_units,
       on_hand, in_transit, recommended_units, dataset_id, run_id
FROM replenishment_report
WHERE model = 'Croston' AND review_date = DATE '2015-10-26'
ORDER BY dataset_id, sku;

-- MAE và bias. Chỉ chấm khi có đủ 14 ngày.
SELECT dataset_id, model, count(*) AS forecasts,
       round(avg(abs(error_units))::numeric, 3) AS mae_14d,
       round(avg(error_units)::numeric, 3) AS bias_14d
FROM forecast_evaluation
WHERE observed_days = 14
GROUP BY dataset_id, model
ORDER BY dataset_id, mae_14d;

-- Dự báo chưa đủ dữ liệu để tính sai số.
SELECT dataset_id, origin_date, observed_days, count(*) AS forecasts
FROM forecast_evaluation
WHERE observed_days < 14
GROUP BY dataset_id, origin_date, observed_days
ORDER BY dataset_id, origin_date;
