# HANDOFF — AutoSuite / OfficeFlow (`v0.4.0`)

Cập nhật lần cuối: `2026-12-02`

## 1. Tổng quan bản nâng cấp v0.4.0 (Multi-AI Full Polish & Converter/OCR Overhaul)

Phối hợp trực tiếp 2 chuyên gia AI (**Converter and OCR Debugger (Pro)** & **Top-Web UX Polish Designer (Flash)**), đối chiếu với **iLovePDF, Smallpdf, Convertio, Adobe Acrobat Online**, xử lý triệt để mọi lỗi thực tế người dùng báo cáo:

1. **Sửa triệt để lỗi chuyển Word / Office → PDF (`validation.py`, `converter.py`, `cli.py`, `naming.py`)**:
   - **Mở rộng hỗ trợ đầy đủ định dạng Word/Office**: Chấp nhận `.doc` (cả nhị phân OLE2/CFB, HTML giả `.doc` từ cổng dịch vụ công/MISA, RTF giả `.doc`, Word 2003 XML), `.docx`, `.odt`, `.rtf`, `.xls`, `.xlsx`, `.ods`, `.ppt`, `.pptx`, `.odp`. Vẫn chặn an toàn tệp chứa macro (`.docm`, `.xlsm`, `.pptm`) và kiểm tra mật khẩu OOXML chính xác (so khớp tên tệp trong ZIP không phân biệt hoa/thường).
   - **Gia cố `LibreOfficeConverter`**: Thêm cờ `--invisible --nofirststartwizard` và `SAL_DISABLE_OPENCL=1` tránh treo GPU; tự động fallback sang `--convert-to pdf` khi bộ lọc chỉ định gặp ngoại lệ; tìm tệp PDF đầu ra chịu được khác biệt chuẩn hóa Unicode; dọn sạch cây tiến trình `soffice.bin` bằng `taskkill /F /T /PID` khi timeout trên Windows; mở rộng `ThreadPoolExecutor(max_workers=2)` trong `webapp.py` để tác vụ OCR nặng không làm nghẽn hàng đợi chuyển Word → PDF.
   - **Sửa lỗi dính chế độ trên giao diện (`app.js`)**: Đặt tab `Word / Office → PDF` rõ ràng ngay hàng đầu, tự động reset về chế độ *Tự động nhận diện* khi bấm *Chuyển đổi tệp khác*, không còn cảnh chọn Word mà nút chuyển bị khóa.

2. **Sửa triệt để lỗi Scan / Ảnh → PDF OCR (`ocr.py`, `validation.py`, `daemon_24x7.py`)**:
   - **Mở rộng định dạng ảnh thực tế**: Hỗ trợ thêm `.webp` và `.jfif` (ảnh tải từ Zalo, Messenger, Chrome, điện thoại), bật `ImageFile.LOAD_TRUNCATED_IMAGES = True` (không crash ảnh JPEG bị cắt cụt từ điện thoại), nâng ngưỡng pixel an toàn lên `250 MP` cho ảnh camera độ phân giải cao.
   - **Chuẩn hóa mọi ảnh về khổ giấy A4 chuẩn (`_normalize_image_to_png` + `_images_to_clean_a4_pdf`)**:
     - Tự xoay đúng chiều theo EXIF (`exif_transpose`), sửa tỉ lệ DPI không vuông (fax TIFF), xử lý ảnh xám 16-bit (`I;16`/`F`) không bị trắng xóa, trải nền trắng tinh cho ảnh trong suốt (`RGBA`/`LA`/`P`), phóng nhẹ ảnh chụp màn hình nhỏ (`< 1200 px`) và giảm nhẹ ảnh 12–50MP (`> 2800 px`) để chữ sắc nét mà vẫn nhẹ RAM.
     - Ép mọi trang ảnh đơn và ảnh ghép lên đúng khổ **A4 Dọc (`595×842 pt`)** hoặc **A4 Ngang (`842×595 pt`)** đồng đều qua `img2pdf` — hết hoàn toàn lỗi trang PDF nhỏ như con tem hoặc to như áp phích.
   - **Tối ưu OCRmyPDF tiếng Việt thực tế**: Bật `--deskew`, `--rotate-pages --rotate-pages-threshold 2.5` (xoay thẳng ảnh chụp nghiêng/ngang bị mất EXIF), tự phát hiện nền ảnh chụp tối/bóng đổ để bật `--tesseract-thresholding adaptive-otsu`, kèm cơ chế tự retry chế độ an toàn và tự tìm `ocrmypdf.exe` trong `.venv/Scripts` + đặt `PYTHONUTF8=1` cho `daemon_24x7.py`.

3. **Hoàn thiện giao diện & trải nghiệm chuẩn Top Web (`src/officeflow/static/{index.html, styles.css, app.js}` — `?v=6`)**:
   - **Bố cục gọn gàng**: Thanh đỉnh chỉ còn Thương hiệu & Tài khoản; dải tiến trình `1 Chọn tệp — 2 Xử lý — 3 Tải xuống` đặt mảnh ở đầu vùng làm việc (ẩn khi vào Đăng nhập / Tài khoản / Quản trị); công tắc `Tự chạy ngay` đặt ngay thanh dưới vùng thả tệp.
   - **5 chế độ chuyển đổi có icon SVG & màu nhận diện riêng (`--mode-accent`)**: Tím Indigo (Tự động), Đỏ PDF (Word/Office → PDF), Xanh Cobalt (PDF → Word giữ bảng), Xanh Teal (Scan/Ảnh → PDF OCR), Vàng Hổ Phách (Ghép Ảnh → 1 PDF).
   - **Danh sách tệp nâng cao**: Ảnh thu nhỏ `40×40` (có giải phóng `URL.revokeObjectURL` tránh rò RAM), kéo thả & nút `↑`/`↓` sắp xếp thứ tự trang (`Trang 1`, `Trang 2`…) trước khi ghép PDF, hiển thị lý do lỗi ngay trên từng dòng + nút `Loại bỏ tệp lỗi`, chỉ gửi tệp hợp lệ lên máy chủ.
   - **Màn hình đang xử lý & Tải xuống**: Đồng hồ đếm giây thực `00:04`, thanh tiến độ shimmer mượt, danh sách trạng thái từng tệp theo SSE, giữ lại tệp để bấm **`↻ Giữ tệp & Thử lại`** nếu gặp lỗi; nút **`👁 Xem trước`** ngay trên thẻ tải xuống, link **`Mở PDF trong tab mới ↗`**, checkbox **`Chọn tất cả`** cho lô nhiều tệp, xác thực tức thì trên form Đăng nhập/Đăng ký/Đổi mật khẩu và hộp thoại xác nhận cho thao tác Admin.

4. **Các năng lực nền tảng vẫn giữ nguyên vẹn (`v0.3.0` – `v0.3.2`)**:
   - Starlette + Uvicorn siêu nhẹ RAM (`< 45 MB` khi chờ), luồng upload `64 KB`, tải xuống streaming chuẩn MP4/MP3 (`<a download>` + `showSaveFilePicker`/`showDirectoryPicker`).
   - Động cơ PDF → Word 3 nhánh (`visual_layout` giữ 100% slide/ảnh 16:9, `pdf2docx` giữ bố cục gốc, PDFium dựng bảng không khung kẻ).
   - Hệ thống Tài khoản, Đăng nhập / Đăng ký, Cookie `HttpOnly` HMAC-SHA256 Sliding Expiration, Lịch sử cá nhân và Phân quyền `Admin`/`User`.

## 2. Trạng thái kiểm thử & vận hành

- **Kiểm thử tự động**: **39/39 bài kiểm thử PASS** (bao gồm chuyển `.doc`/`.rtf`/`.docx`/`.xlsx`/`.pptx` → PDF, chuẩn hóa ảnh `.webp`/`.jfif`/RGBA/ngang/nhỏ sang PDF A4 OCR, ghép nhiều ảnh, PDF → Word giữ bảng & slide 16:9, Auth & RBAC 401/403).
- **Dịch vụ chạy ngầm 24/24 trên máy**: `src/officeflow/daemon_24x7.py` + `Startup\AutoSuite-24x7.vbs` tự động duy trì Uvicorn tại `http://autosuite.localhost:8501`.
- **GitHub Remote**: `https://github.com/DangHuu102/AutoSuite-.git` (tự động commit & push sau mỗi bản nâng cấp).
