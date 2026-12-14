# HTJ Helpdesk Agent

Hệ thống **Helpdesk Agent tối thiểu** cho thương hiệu **HTJ**, hỗ trợ phân loại ý định khách hàng và tra cứu thông tin đơn hàng, tồn kho theo kiến trúc vòng lặp có kiểm soát (`max_steps=5`) và chống lặp hành động (`seen_actions`).

## Giới thiệu doanh nghiệp HTJ

**HTJ** là thương hiệu chuyên kinh doanh **kim cương tự nhiên kiểm định quốc tế GIA** và **trang sức kim cương cao cấp**, bao gồm:
- Nhẫn cầu hôn, nhẫn cưới kim cương
- Dây chuyền, mặt dây chuyền kim cương
- Bông tai kim cương
- Dịch vụ thiết kế và chế tác trang sức theo yêu cầu riêng

## 5 loại yêu cầu khách hàng thường gửi

Hệ thống hỗ trợ phân loại và xử lý 5 nhóm yêu cầu trọng tâm (tương ứng các intent trong `IntentSchema`):

1. `check_order`: Tra cứu trạng thái đơn hàng, tiến độ chế tác ổ trang sức hoặc lịch giao nhận dự kiến (theo mã đơn hàng `order_id` hoặc số điện thoại `phone`).
2. `check_inventory`: Kiểm tra tình trạng tồn kho viên kim cương rời hoặc trang sức thành phẩm (theo mã `SKU`, trọng lượng `carat`, nước màu, độ tinh khiết, loại sản phẩm).
3. `gia_certification`: Hỏi thông tin chứng thư kiểm định **GIA** (mã số báo cáo GIA, thông số 4C: Carat, Color, Clarity, Cut, xác nhận giấy kiểm định đi kèm sản phẩm).
4. `buyback_exchange`: Tư vấn chính sách thu mua lại, đổi sản phẩm hoặc nâng cấp (upgrade) viên kim cương tại HTJ.
5. `custom_booking`: Đặt lịch hẹn xem kim cương trực tiếp tại showroom hoặc đặt lịch tư vấn thiết kế, chế tác trang sức theo yêu cầu.

## Cấu trúc dự án

```text
agent_help_desk/
├── .gitignore          # Loại trừ file nội bộ, secrets, cache và môi trường ảo
├── README.md           # Tài liệu giới thiệu HTJ và hướng dẫn sử dụng
├── requirements.txt    # Danh sách thư viện phụ thuộc
├── data/               # Dữ liệu JSON mẫu (đơn hàng & tồn kho HTJ)
├── src/                # Mã nguồn schema, tools tra cứu và HelpdeskAgent
├── runs/               # Kết quả chạy mẫu (UTF-8)
└── main.py             # Script chạy kịch bản mẫu
```

## Hướng dẫn cài đặt & chạy dự án

### 1. Tạo môi trường ảo và cài đặt thư viện

Trên Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Cấu hình biến môi trường (tùy chọn)

- Hệ thống chạy được **hoàn toàn offline** với bộ lập kế hoạch deterministic, không yêu cầu API key.
- Không hardcode API key trong mã nguồn. Nếu muốn bật chế độ gọi LLM tương thích OpenAI (tùy chọn), có thể thiết lập qua biến môi trường:

```powershell
$env:OPENAI_API_KEY="your-api-key"
$env:HTJ_USE_LLM="1"
```

### 3. Chạy kịch bản mẫu

```powershell
.\.venv\Scripts\python.exe main.py
```

Kết quả chạy các câu hỏi mẫu sẽ được hiển thị trên console và lưu tại `runs/buoi1.txt` (mã hóa UTF-8).
