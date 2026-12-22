# AutoSuite (OfficeFlow v1.0)

> 🚀 **Phiên bản Máy chủ chính thức (24/7, đầy đủ Word/Excel/PPT, OCR, Tài khoản & Trợ lý AI):**  
> **https://autosuite.expsolution.io**
>
> 🌐 **Phiên bản tĩnh GitHub Pages (chạy trực tiếp trên trình duyệt, không cần đăng nhập):**  
> **https://danghuu102.github.io/AutoSuite-/**

**AutoSuite** là bộ công cụ xử lý tài liệu văn phòng tốc độ cao, nhẹ RAM và tôn trọng quyền riêng tư — hỗ trợ cả **bản Máy chủ đầy đủ (Ubuntu VPS / Docker / Windows)** với LibreOffice, OCRmyPDF, hệ thống tài khoản, xác minh OTP Gmail, Trợ lý AI đa định dạng & Dark Mode, lẫn **bản Web tĩnh trên GitHub Pages**.

---

## Tính năng chính

### 1. Phiên bản GitHub Pages (`docs/`) — Chạy 100% trực tiếp trên trình duyệt
Toàn bộ 8 công cụ chạy ngay trên thiết bị của người dùng (tệp **không** rời khỏi máy):

| Công cụ | Tính năng chi tiết |
| :--- | :--- |
| **Word / Excel → PDF** | Chuyển `.docx`, `.xlsx`, `.xls`, `.csv` (UTF-8 tiếng Việt), `.txt`, `.rtf` sang PDF nhiều trang chuẩn khổ A4 (tự xoay ngang bảng rộng, chống XSS). |
| **PDF → Word (`.docx`)** | Tự nhận diện bảng biểu (tạo bảng Word có viền), tự giữ bố cục ảnh cho slide/Canva, hoặc chạy **OCR tiếng Việt** cho PDF scan. |
| **Scan / Ảnh → PDF OCR** | Hỗ trợ PNG, JPG, WebP, BMP, **HEIC iPhone** & PDF scan — chạy **Tesseract.js OCR (`vie+eng`)** nhúng lớp chữ Unicode tiếng Việt tìm kiếm được (`Ctrl+F`), kèm nút **Sao chép chữ** và **Tải `.TXT`**. |
| **Ghép PDF / Ghép Ảnh** | Gộp nhiều tệp PDF hoặc nhiều ảnh thành 1 PDF chuẩn A4, hỗ trợ kéo thả đổi thứ tự trang. |
| **Nén PDF** | 2 chế độ: **Tối ưu cấu trúc** (giữ chữ sắc nét) và **Nén mạnh** (giảm tối đa dung lượng gửi Email / Zalo). |
| **Tách / Xoay PDF** | Trích xuất theo khoảng trang (`1-3, 5`), tách từng trang lẻ hoặc xoay `90° / 180° / 270°`. |
| **PDF → Ảnh** | Xuất từng trang PDF sang PNG / JPG độ phân giải 2x, tải lẻ hoặc gom thành 1 tệp `.ZIP`. |
| **Xem trước & Hỏi đáp tài liệu** | Xem trước PDF (tự dùng `<canvas>` trên điện thoại) / Word `.docx` và **Trợ lý tóm tắt / trích dẫn `[Trang N]`** ngay trên màn hình kết quả. |

*(Tùy chọn nâng cao: Bấm nút **`Chạy trực tiếp · 100% riêng tư`** ở góc phải để kết nối máy chủ AutoSuite riêng khi cần chuyển `.doc` / `.pptx` đời cũ bằng LibreOffice gốc hoặc dùng Ollama AI.)*

---

### 2. Phiên bản Máy chủ đầy đủ (`src/officeflow/`) — Siêu nhẹ RAM (`~37–55 MB`)
- **Trang chủ giới thiệu & Lưới 11 công cụ:** Giao diện giới thiệu trực quan cho khách chưa đăng nhập (hướng dẫn 3 bước + xem trước Trợ lý AI), lọc theo nhóm, tìm kiếm không dấu tiếng Việt, hỗ trợ đầy đủ **Sáng / Tối (Dark Mode)**.
- **Nền tảng Starlette + Uvicorn + Vanilla SPA:** Không phụ thuộc frontend nặng, stream tệp theo khối `64 KB` trực tiếp ra đĩa tạm và tự động dọn rác khi hết hạn.
- **Định dạng & Công cụ PDF mở rộng:** Chuyển trọn bộ `.doc`, `.docx`, `.xls`, `.xlsx`, `.ppt`, `.pptx`, `.odt`, `.ods`, `.odp`, `.rtf`, `.heic`, `.tiff` bằng **LibreOffice** & **OCRmyPDF + Tesseract**; bổ sung **Khóa/Mở mật khẩu PDF (AES-256)**, **Đóng dấu chìm & Đánh số trang tiếng Việt**, **Ghép kết quả hàng loạt (không cần upload lại)** và kiểm tra tham số trước khi tải lên.
- **Trợ lý AI Hỏi đáp & Tóm tắt tài liệu (Streaming SSE):**
  - Đọc và tóm tắt trực tiếp file **PDF (kể cả PDF scan qua OCR), Word (`.docx`), PowerPoint (`.pptx`), Excel (`.xlsx`), Ảnh chụp và TXT**; tự động dọn sạch lịch sử chat khi đăng xuất.
  - Trả chữ theo thời gian thực (SSE), hỗ trợ nút **Dừng**, chống prompt-injection, giới hạn tần suất (rate limit) và cô lập quyền truy cập theo tài khoản sở hữu.
- **Hệ thống Tài khoản, OTP Gmail & Phân quyền (RBAC):** Đăng ký (hỗ trợ xác minh OTP 6 số qua Gmail SMTP & Quên mật khẩu), đăng nhập cookie HttpOnly có thu hồi phiên (`token_version`), lưu/xóa lịch sử cá nhân và trang **Quản trị (`Admin`)** (tìm kiếm tài khoản, khóa/mở khóa, đặt lại mật khẩu, sao lưu DB `.db` trực tuyến, nhật ký Audit Log, cảnh báo mật khẩu mặc định).
- **Bảo mật:** Chặn file có macro (`.docm`, `.xlsm`, `.pptm`), mã hóa mật khẩu SMTP khi lưu trữ, bảo vệ chống DNS Rebinding & CSRF (`LocalOriginMiddleware`), chặn toàn bộ endpoint nhạy cảm bằng `require_auth`.

---

## Cấu trúc dự án

```text
AutoSuite/
├── docs/                        # Bản GitHub Pages chạy 100% trên trình duyệt
│   ├── index.html               # Giao diện chính (đường dẫn tương đối)
│   ├── styles.css               # Hệ thống giao diện & responsive mobile
│   └── app.js                   # Engine PDF/DOCX/XLSX/Tesseract.js/ZIP/Q&A
├── src/officeflow/              # Bản Máy chủ đầy đủ (Python 3.12 + Starlette)
│   ├── webapp.py                # API, SSE, Auth, CORS/CSRF, BoundedJobStore
│   ├── converter.py             # Chuyển đổi Office ↔ PDF & PDF → Word giữ bảng
│   ├── ocr.py                   # OCRmyPDF + Tesseract + chuẩn hóa ảnh A4/HEIC
│   ├── pdf_tools.py             # Ghép / Nén / Tách / Xoay / PDF → Ảnh
│   ├── doc_chat.py              # Chatbot Hỏi đáp & Tóm tắt tài liệu 3 tầng
│   ├── auth.py                  # Tài khoản SQLite, phiên đăng nhập & RBAC Admin
│   ├── cli.py                   # Giao diện dòng lệnh `officeflow`
│   └── static/                  # Giao diện SPA cho bản máy chủ
├── tests/                       # Bộ kiểm thử tự động (unittest + ASGI)
├── .github/workflows/pages.yml  # Tự động deploy `docs/` lên GitHub Pages
├── Dockerfile & docker-compose.yml & Caddyfile
└── README.md
```

---

## Cài đặt & Khởi chạy

### Cách 1: Chỉ sửa / chạy bản GitHub Pages (`docs/`) — Không cần cài Python
Chỉ cần mở thư mục `docs/` trong VS Code và bật extension **Live Server**, hoặc chạy:
```powershell
npx serve docs
```

### Cách 2: Chạy bằng Docker (Khuyên dùng cho nhóm & VPS)
Tự động có đủ Python 3.12, LibreOffice, font tiếng Việt và Tesseract OCR (`vie + eng`):
```bash
docker compose up -d --build
```
Truy cập `http://localhost:8501`.  
Để kết nối từ trang GitHub Pages tới máy chủ của bạn, truyền thêm biến môi trường:
```bash
OFFICEFLOW_CORS_ORIGINS=https://danghuu102.github.io docker compose up -d
```

### Cách 3: Cài trực tiếp trên Windows
**Yêu cầu:** Python 3.12 (`uv`), [LibreOffice](https://www.libreoffice.org/), [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki) (kèm gói `vie`, `eng`, `osd`).

```powershell
git clone https://github.com/DangHuu102/AutoSuite-.git
cd AutoSuite-
uv venv --python 3.12
.\.venv\Scripts\Activate.ps1
uv pip install -e ".[desktop]"
```

- **Chạy Web cục bộ (`http://autosuite.localhost:8501`):** Nhấp đúp `Chay-AutoSuite.bat` hoặc chạy:
  ```powershell
  python -m uvicorn officeflow.webapp:app --app-dir src --host 127.0.0.1 --port 8501
  ```
- **Chạy ngầm 24/24 cùng Windows:** Nhấp đúp `Cai-dat-tu-chay-khi-bat-may.bat` hoặc `python -m officeflow.daemon_24x7`.
- **Mở cửa sổ Desktop (WebView2):** `officeflow-desktop`.

---

## Biến môi trường tùy chọn

| Biến môi trường | Mặc định | Mô tả |
| :--- | :--- | :--- |
| `OFFICEFLOW_ALLOWED_HOSTS` | `127.0.0.1, localhost, autosuite.localhost` | Danh sách domain được phép truy cập khi deploy lên VPS. |
| `OFFICEFLOW_CORS_ORIGINS` | *(trống)* | Origin được phép gọi API chéo trang (VD: `https://danghuu102.github.io`). |
| `OFFICEFLOW_MAX_JOBS` | `32` | Số lô chuyển đổi tối đa lưu đồng thời trong bộ nhớ tạm. |
| `OPENAI_API_KEY` | *(trống)* | Khóa OpenAI (tùy chọn cho Chatbot Cloud khi người dùng tích đồng ý). |
| `OFFICEFLOW_OPENAI_MODEL` | `gpt-4o-mini` | Model OpenAI mặc định. |

---

## Hướng dẫn làm việc nhóm (Git Workflow)

1. **Kéo code mới nhất trước khi làm:**
   ```powershell
   git checkout master
   git pull origin master
   ```
2. **Tạo nhánh riêng cho phần việc của mình** (không sửa trực tiếp trên `master`):
   ```powershell
   git checkout -b feat/ten-tinh-nang
   ```
3. **Kiểm tra trước khi đẩy code:**
   ```powershell
   # Kiểm tra cú pháp JS (Frontend / GitHub Pages)
   node --check docs/app.js
   node --check src/officeflow/static/app.js

   # Chạy toàn bộ kiểm thử Backend
   .\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
   ```
4. **Đẩy nhánh & mở Pull Request vào `master`:**
   ```powershell
   git add .
   git commit -m "feat: mo ta ngan gon thay doi"
   git push -u origin feat/ten-tinh-nang
   ```
   Sau đó tạo **Pull Request** trên GitHub để thành viên khác xem lại và bấm **Merge**.
   > **Lưu ý:** Không commit file `.env`, khóa `OPENAI_API_KEY`, file `.db`, hoặc thư mục `.venv/`.

---

## Dùng qua Dòng lệnh (CLI)

```powershell
# Kiểm tra môi trường cục bộ
officeflow doctor

# Chuyển PDF sang Word (.docx) giữ nguyên bảng biểu
officeflow convert .\Bang-ke-chi-phi-2026.pdf --output-dir .\Out --to docx

# Chuyển Office & Ảnh Scan sang PDF có OCR + Xuất báo cáo CSV/JSON
officeflow convert .\Bao-cao.docx .\Scan.png --output-dir .\PDF --ocr-language vie --report-csv .\PDF\report.csv

# Ghép nhiều ảnh chụp thành 1 tệp PDF nhiều trang
officeflow convert .\Trang-1.png .\Trang-2.png --output-dir .\PDF --merge-images Ho-so-ghep.pdf

# Phân loại PDF bằng AI cục bộ (Ollama)
officeflow ai models
officeflow ai classify .\PDF\Bao-cao.pdf --provider ollama --model qwen3.5:4b --filter "Giữ tài liệu hành chính"
```
