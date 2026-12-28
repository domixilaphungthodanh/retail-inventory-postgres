# Dự báo và đề xuất nhập hàng bằng PostgreSQL

Dự báo tổng doanh số 14 ngày, sau đó dùng SQL để tính số lượng cần đặt thêm cho mỗi sản phẩm. Mỗi đề xuất có thể truy lại mô hình, ngày dự báo, dữ liệu đầu vào, tồn hiện có và hàng đang về.

[Mở notebook Jupyter](notebooks/retail_inventory_postgres.ipynb) · [Đọc báo cáo HTML](reports/inventory_report.html) · [Xem đề xuất nhập hàng](reports/recommendations.csv) · [Học SQL từng bước](docs/huong-dan-sql.md)

## Kết quả kiểm chứng

- 20 SKU ở cửa hàng CA_1 và 35.021 dòng doanh số từ M5.
- 1.500 dự báo có đủ dữ liệu để tính sai số và khớp với dự án Python trước. 60 dự báo ở lượt xem xét cuối chỉ có 7 ngày quan sát.
- 10.920 dòng tồn kho mô phỏng khớp bản Python. Cả 1.560 đề xuất nhập hàng do SQL tính đều khớp lượng đặt hàng của mô phỏng.
- Croston đạt MAE thấp nhất, 15,23 sản phẩm mỗi SKU trong kỳ dự báo 14 ngày. [Bảng MAE và bias](reports/forecast_metrics.csv)

M5 cung cấp doanh số quan sát. Tồn kho, đơn nhập và lượng thiếu hàng là số mô phỏng theo quy tắc xem xét tồn mỗi 7 ngày và giao sau 7 ngày. [Nguồn dữ liệu M5](https://zenodo.org/records/12636070)

## Mở báo cáo từ terminal

Chạy từ thư mục dự án. Hai lệnh đọc kết quả đã xuất, nên không cần khởi động Docker.

~~~powershell
python open_report.py
python open_report.py --terminal
~~~

Lệnh đầu mở báo cáo HTML trong trình duyệt mặc định. Lệnh thứ hai in bảng MAE và bias trong terminal. Bạn cũng có thể truyền đường dẫn đến open_report.py khi đang đứng ở thư mục khác.

## Mở notebook từ PowerShell

Chạy từ thư mục dự án. Notebook đọc các CSV đã xuất và có sẵn kết quả để xem ngay trên GitHub. Để chạy lại từng ô, dùng môi trường Python đã cài các thư viện của dự án rồi thêm Jupyter Notebook.

~~~powershell
.\.venv\Scripts\python.exe -m pip install notebook==7.6.5
.\.venv\Scripts\python.exe -m notebook notebooks/retail_inventory_postgres.ipynb
~~~

Các phần đầu chạy với CSV. Bật run_postgres trong ô cuối khi muốn truy vấn dữ liệu trực tiếp từ PostgreSQL.

## Chạy lại trên Windows

Cần Docker Desktop đang chạy và Python 3.12. Đặt thư mục này cạnh [retail-inventory-forecasting](https://github.com/domixilaphungthodanh/retail-inventory-forecasting) để dùng lại công thức, tham số và bảng đối chiếu.

Nếu dự án cũ chưa có data/sales.csv, chạy các lệnh sau **trong thư mục dự án cũ**. Lần đầu tải bản M5 khoảng 48 MB.

~~~powershell
python -m pip install pandas==3.0.6 numpy==2.5.4
python prepare_data.py
~~~

Sau đó chạy trong thư mục **retail-inventory-postgres**.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe setup_local.py
docker compose up -d --wait
.\.venv\Scripts\python.exe pipeline.py
~~~

- setup_local.py tạo .env với mật khẩu cục bộ. Tệp này được Git bỏ qua.
- Docker Compose chạy PostgreSQL 17 tại 127.0.0.1:55432. Nếu cổng bận, đổi PG_PORT trong .env trước khi khởi động. Dùng docker compose stop để dừng container và giữ dữ liệu.
- pipeline.py tạo bảng, nhập M5, chạy dự báo và ghi kết quả trong reports. Nếu thư mục dự án cũ ở nơi khác, truyền đường dẫn bằng --source.

## Tệp để đọc

| Tệp | Nội dung |
|---|---|
| [sql/schema.sql](sql/schema.sql) | Bảng, khóa chính, khóa ngoại và quy tắc kiểm tra |
| [sql/views.sql](sql/views.sql) | Truy vấn tính đề xuất nhập hàng và sai số dự báo |
| [sql/examples.sql](sql/examples.sql) | Ba truy vấn mẫu để chạy trong psql |
| [docs/huong-dan-sql.md](docs/huong-dan-sql.md) | Sơ đồ, từ điển dữ liệu và ví dụ tính tay |
| [reports/forecasts.csv](reports/forecasts.csv) | Dự báo từng SKU, mã lần chạy và số ngày có doanh số đối chiếu |
