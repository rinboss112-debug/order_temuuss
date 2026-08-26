# 4Seller Order Manager for Temu US

Tool xử lý đơn Temu US **chỉ thông qua 4Seller**. Ứng dụng không đăng nhập, gọi API hay tự động hóa giao diện Temu.

## Phương thức tích hợp 4Seller đã xác minh

Tại thời điểm kiểm tra, Help Center công khai của 4Seller mô tả:

- xuất order theo template và theo trạng thái, tối đa 100.000 order/lần;
- mua, tải/in shipping label và plugin in của 4Seller;
- tự mark shipped sau khi label được in (tùy cấu hình tài khoản).

Chưa thấy tài liệu Open API công khai, ổn định cho cả đọc order và tải label. Vì vậy dự án có hai adapter:

1. `csv` (dùng được ngay): đọc file export từ 4Seller. Label URL/path phải là một cột trong template export hoặc được bổ sung từ luồng tải label của 4Seller.
2. `api` (điểm cắm): chỉ bật khi 4Seller cấp base URL, token và schema chính thức cho tài khoản. Không suy đoán endpoint production.

Nếu cần browser automation, hãy dùng trình duyệt chỉ để đăng nhập **4Seller**, lọc/export order và tải label về thư mục incoming. Automation này nên là lớp thu thập bên ngoài; core processor vẫn nhận CSV/file và không bao giờ mở Temu. Selector giao diện không được hard-code trong core vì có thể thay đổi và dễ gây thao tác nhầm.

## Kiến trúc

```text
4Seller API hoặc CSV export
          |
          v
4seller_adapter -> order_processor -> sheet_matcher / product_resolver
                         |                    |
                         v                    v
                  SQLite ledger          Google Sheet
                         |
                         v
               label_manager -> print_manager logic
```

- `app/adapters/`: interface, CSV adapter, điểm cắm API 4Seller.
- `app/order_processor.py`: state machine và xử lý order nhiều item.
- `app/sheet_matcher.py`: đọc Catalog, upsert kết quả theo `Unique Key + Item Index`.
- `app/product_resolver.py`: SKU exact trước, title fuzzy sau; ambiguous chuyển REVIEW.
- `app/label_manager.py`: tải label, SHA-256, in đúng một lần.
- `app/database.py`: `processed_orders`, `print_jobs`, `event_logs` trong SQLite.
- `app/main.py`: FastAPI; `run_once.py`: chạy batch một lần.

## Trạng thái và an toàn retry

- `DONE`: tất cả item match đủ title + image, Sheet cập nhật thành công và print job `CONFIRMED`.
- `REVIEW`: thiếu/duplicate/ambiguous SKU-title-image hoặc kết quả in không chắc chắn.
- `ERROR`: lỗi file, API, Google Sheets, tải label hoặc lỗi hệ thống xác định.

Unique key là `lower(shop_id):order_id`. Label được nhận diện thêm bằng SHA-256. Unique constraint `(unique_key, label_hash)` ngăn tạo print job trùng.

Nếu lệnh in đã được gửi nhưng timeout/exit lỗi, job chuyển `UNCERTAIN` hoặc `FAILED_AFTER_SEND`, order chuyển `REVIEW`, và hệ thống **không tự in lại**. Người vận hành phải kiểm tra queue/máy in. Retry thủ công chỉ mở lại order; khóa print job vẫn còn. Lỗi trước khi gửi được retry tối đa `MAX_RETRIES`.

> `CONFIRMED` trong chế độ `command` nghĩa là chương trình in trả exit code 0. Với môi trường cần xác nhận vật lý, hãy thay command bằng print gateway trả job ID/trạng thái spooler, rồi chỉ trả 0 sau khi gateway xác nhận.

## Cài đặt trên Windows

Yêu cầu Python 3.11+.

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Điền `.env`; credential không được commit. Khởi động API:

```powershell
uvicorn app.main:app --reload
```

Hoặc xử lý một batch:

```powershell
python run_once.py
```

### Chạy giao diện Streamlit để test

```powershell
streamlit run streamlit_app.py
```

Mở `http://localhost:8501`. Chọn sample hoặc upload hai CSV, sau đó bấm **Xử lý batch**. Mặc định order đủ match vẫn là REVIEW vì chưa có xác nhận in. Bật **Mô phỏng máy in xác nhận thành công** để test nhánh DONE. Chạy lại cùng batch để thấy `SKIPPED_DUPLICATE`.

Bản demo Streamlit không gọi Google Sheets, 4Seller API hoặc tải/in label thật. Nó dùng đúng parser, model và product resolver của core app để kiểm tra logic an toàn trước khi cấu hình production.

API chính:

- `GET /health`
- `POST /runs`
- `GET /orders?limit=100`
- `GET /events?limit=200&unique_key=...`
- `POST /orders/retry?unique_key=temu-us-main%3ATMU-10001`

Không chạy đồng thời nhiều worker/scheduler cho `POST /runs` trong bản SQLite này. Claim order là atomic, nhưng một worker định kỳ vẫn là cấu hình vận hành đơn giản và an toàn nhất.

Nếu process bị dừng đột ngột, claim `PROCESSING` được coi là stale sau `PROCESSING_STALE_SECONDS`; lần chạy sau có thể nhận lại order. Print job vẫn giữ trạng thái riêng, nên crash sau khi gửi lệnh in sẽ không gây tự in lại.

## Google Sheets API

1. Tạo Google Cloud project, bật **Google Sheets API**.
2. Tạo Service Account và tải JSON key vào `credentials/google-service-account.json`.
3. Share Google Sheet cho email của Service Account với quyền Editor.
4. Lấy spreadsheet ID trong URL và điền `GOOGLE_SPREADSHEET_ID`.
5. Tạo tab `Catalog`; hàng đầu phải có đúng các cột:

```text
SKU | Original Title | Image URL | Aliases
```

`Aliases` không bắt buộc, nhiều alias ngăn bằng `|`. Mẫu nằm tại `samples/catalog.csv`.

6. Tạo tab `Orders`. Có thể để trống để app ghi header, hoặc import `samples/orders_sheet_headers.csv`.

App upsert từng item theo `Unique Key + Item Index`, nên retry sau lỗi Sheet không tạo thêm dòng cho cùng item.

## Chuẩn bị export từ 4Seller

Trong 4Seller, tạo Order Export Template với các trường tương ứng rồi đổi header thành schema dưới đây nếu tên cột gốc khác:

| Cột | Ý nghĩa |
|---|---|
| `order_id` | Order number từ 4Seller |
| `shop_id` | Shop/account trong 4Seller |
| `sku` | Shop SKU hoặc warehouse SKU đã chọn làm chuẩn |
| `quantity` | Số lượng item |
| `item_price` | Giá mỗi item |
| `order_price` | Tổng giá order |
| `currency` | Thường là USD |
| `item_title` | Title item trong order |
| `label_url` | HTTPS URL do 4Seller cung cấp hoặc path PDF đã tải từ 4Seller |

Mỗi item là một dòng; các dòng cùng `shop_id + order_id` được gom thành một order. Xem `samples/4seller_orders.csv`. Đặt file thật tại `data/incoming/4seller_orders.csv`.

Nếu export không có `label_url`, luồng fallback cần tải PDF label từ màn hình 4Seller và ghi đường dẫn local vào cột này. Tuyệt đối không lấy label trực tiếp từ Temu.

## Dùng API adapter

Chỉ dùng khi nhận được hợp đồng API chính thức từ 4Seller:

```dotenv
FOURSELLER_ADAPTER=api
FOURSELLER_API_BASE_URL=https://api-issued-by-4seller.example
FOURSELLER_API_TOKEN=secret
FOURSELLER_API_ORDERS_PATH=/documented/orders/path
```

Response mặc định dự kiến là list order hoặc `{ "orders": [...] }`, mỗi order theo model:

```json
{
  "order_id": "TMU-10001",
  "shop_id": "temu-us-main",
  "currency": "USD",
  "order_price": "29.98",
  "label_url": "https://4seller-issued-url/label.pdf",
  "items": [
    {"sku": "SKU-RED-M", "quantity": 1, "item_price": "19.99", "title": "Order title"}
  ]
}
```

Khi schema thật khác, chỉ chỉnh `_map_order()` trong `app/adapters/api_adapter.py`.

## Thiết lập máy in

`PRINT_MODE=mock` chỉ dành cho test và mặc định không thể tạo DONE. Production nên cài một PDF reader có CLI, ví dụ SumatraPDF, rồi cấu hình:

```dotenv
PRINT_MODE=command
PRINT_COMMAND='"C:/Program Files/SumatraPDF/SumatraPDF.exe" -print-to "ZDesigner ZD421" "{file}"'
ALLOW_MOCK_PRINT_CONFIRMATION=false
```

Kiểm tra đúng printer, khổ giấy (thường 4x6 inch), orientation và scale bằng một label test trước khi bật scheduler. Không dùng cơ chế auto-mark-shipped của 4Seller song song nếu nó tạo hành vi ngoài quy trình mong muốn.

## Kiểm thử

```powershell
pytest
```

Test hiện có kiểm tra gom nhiều item, resolve SKU và các khóa chống xử lý/in trùng.

## Vận hành đề xuất

1. 4Seller đồng bộ order Temu US.
2. Export order/label từ 4Seller vào file incoming (hoặc dùng API được cấp).
3. Chạy `python run_once.py` theo Windows Task Scheduler, một instance tại một thời điểm.
4. Theo dõi `/orders` và bảng SQLite; xử lý REVIEW thủ công.
5. Sau khi sửa Catalog/printer, gọi endpoint retry rồi chạy batch lại.

Không xóa `data/orders.db` khi đang vận hành: đó là ledger chống trùng và lịch sử print job.

## Deploy Streamlit Community Cloud

1. Tạo một GitHub repository mới và upload toàn bộ source trong thư mục dự án. Không upload `.env`, service-account JSON hoặc `.streamlit/secrets.toml`.
2. Push các file `streamlit_app.py`, `requirements.txt`, `app/`, `samples/` và `.streamlit/config.toml` lên branch `main`.
3. Đăng nhập [Streamlit Community Cloud](https://share.streamlit.io), kết nối GitHub và chọn **Create app**.
4. Chọn repository/branch, đặt entrypoint là `streamlit_app.py`, rồi bấm **Deploy**.
5. Bản demo sample/upload không cần secret. Nếu sau này bật Google Sheets, nhập credential tại **App settings → Secrets**, không commit key vào GitHub.

Community Cloud tự cài các package trong `requirements.txt`. Khi cập nhật code trên GitHub, app sẽ tự deploy lại.

Giới hạn cloud:

- không thể truy cập trực tiếp máy in USB/Windows trong kho;
- session ledger chỉ dùng để test và sẽ mất khi app sleep/restart;
- không dùng demo mode làm production ledger;
- production nên giữ FastAPI/worker trên Windows gần máy in, hoặc dùng một print gateway có xác nhận job ID.

## Tài liệu 4Seller tham khảo

- [Export order theo template](https://www.4seller.com/help/en/doc-article/143-How-to-export-orders-in-batches)
- [One-click fulfillment và plugin in label](https://www.4seller.com/help/en/doc-article/386-How%20to%20Ship%20Orders%20Quickly%20Via%20One-Click%20Fulfillment%3F)
- [Auto-mark shipped sau khi in label](https://www.4seller.com/help/en/doc-article/2087-How-to-Set-Up-Auto-Mark-Shipped-Upon-Label-Printing)
