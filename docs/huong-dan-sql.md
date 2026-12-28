# Từ doanh số M5 đến đề xuất đặt hàng

~~~mermaid
erDiagram
    DATASETS ||--o{ PRODUCTS : version
    DATASETS ||--o{ FORECAST_RUNS : input
    DATASETS ||--o{ SIMULATIONS : input
    PRODUCTS ||--o{ SALES_DAILY : observed
    PRODUCTS ||--o{ DEMAND_FORECASTS : forecast
    FORECAST_RUNS ||--o{ DEMAND_FORECASTS : produces
    PRODUCTS ||--o{ INVENTORY_DAILY : simulated
    SIMULATIONS ||--o{ INVENTORY_DAILY : produces
    DEMAND_FORECASTS o|--o{ INVENTORY_DAILY : review
    INVENTORY_DAILY ||--o| SIMULATED_ORDERS : order
~~~

| Bảng | Một dòng đại diện cho | Trường cần đọc |
|---|---|---|
| datasets | Một bản dữ liệu | dataset_id là mã SHA-256 tính từ hai CSV đầu vào |
| products | Một SKU tại một cửa hàng và bản dữ liệu | demand_group, first_sale, train_zero_share |
| sales_daily | Số bán của một SKU trong một ngày | sale_date, units |
| forecast_runs | Một mô hình và bộ tham số tại một mốc | run_id, config, origin_date, created_at |
| demand_forecasts | Tổng dự báo 14 ngày của một SKU | forecast_units |
| simulations | Một lượt mô phỏng với quy tắc và mô hình đã định | period_start, period_end, config |
| inventory_daily | Tồn của một SKU trong một ngày mô phỏng | opening, received, demand, sold, closing, buffer_units |
| simulated_orders | Một đơn nhập mô phỏng | ordered_on, arrival_on, units |

origin_date là ngày đầu của kỳ dự báo 14 ngày. Lệnh lấy lịch sử dùng sale_date < origin_date. created_at là thời điểm PostgreSQL lưu lần chạy lần đầu. Trong thí nghiệm hồi cứu, hai mốc này khác nhau.

## 1. Tính đề xuất nhập hàng

Đầu ngày, hàng đến hạn được nhập vào tồn khả dụng. Lượng hàng đang về gồm các đơn đặt trước ngày xem xét và có ngày đến sau ngày xem xét. Công thức tránh tính hai lần hàng vừa nhận.

Ví dụ có dự báo 18, đệm 4, tồn khả dụng 9 và hàng đang về 5. Mức mục tiêu là 22, nên đặt thêm 8.

~~~sql
SELECT greatest(0, ceil(18.0 + 4)::integer - 9 - 5) AS recommended_units;
~~~

Lấy đủ 20 dòng cho Croston tại mốc đầu tiên.

~~~sql
SELECT sku, forecast_units, buffer_units, on_hand, in_transit, recommended_units, run_id
FROM replenishment_report
WHERE model = 'Croston' AND review_date = DATE '2015-10-26'
ORDER BY sku;
~~~

Cột simulated_order_units ghi lượng đặt trong mô phỏng Python, để đối chiếu với recommended_units do SQL tính. Nếu database có nhiều bản dữ liệu, thêm điều kiện dataset_id để chọn đúng bản.

## 2. Chấm dự báo khi đủ 14 ngày

View forecast_evaluation tìm doanh số từ origin_date đến origin_date + 13. Khóa chính bảo đảm mỗi ngày có tối đa một bản ghi cho một SKU. Một dòng doanh số bằng 0 vẫn tính là ngày có dữ liệu. Khi observed_days nhỏ hơn 14, SQL giữ actual_units và error_units ở NULL.

~~~sql
SELECT model, count(*) AS forecasts,
       round(avg(abs(error_units))::numeric, 2) AS mae_14d
FROM forecast_evaluation
WHERE observed_days = 14
GROUP BY model
ORDER BY mae_14d;
~~~

Chạy lệnh sau trong thư mục dự án để mở psql, rồi dán truy vấn muốn thử. Gõ \q để thoát.

~~~powershell
docker compose exec db psql -U inventory -d inventory
~~~

M5 ghi số bán quan sát. Dự án dùng số bán làm đại diện cho nhu cầu. Tồn kho, hàng đang về và số lượng thiếu đều thuộc mô phỏng.
