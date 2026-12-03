# HANDOFF — AutoSuite / OfficeFlow (`v0.5.0`)

Cập nhật lần cuối: `2026-12-03`

## 1. Tổng quan bản nâng cấp v0.5.0 (Giải quyết triệt để toàn bộ 12 điểm đau thực tế)

1. **Bộ công cụ PDF thiết yếu hoàn chỉnh chuẩn iLovePDF / Smallpdf (`src/officeflow/pdf_tools.py` — lazy import, 0 MB RAM khi chờ)**:
   - **Ghép PDF / Ảnh (`merge`)**: Tự nhận diện ghép 2+ PDF thành 1 PDF theo đúng thứ tự kéo thả, hoặc ghép 2+ ảnh scan thành 1 PDF chuẩn A4 có OCR.
   - **Nén PDF (`compress_pdf`)**: 2 chế độ **Cân bằng** (nén luồng + gom đối tượng trùng + tối ưu ảnh > 1800px giữ nét chữ) và **Nén mạnh** (giảm dung lượng tối đa cho cổng nộp hồ sơ 2–5 MB), hiển thị ngay `% giảm dung lượng`.
   - **Tách / Xoay PDF (`split_pdf`)**: Tách theo khoảng trang linh hoạt (`1-3, 5, 7-9`), tách rời mỗi trang thành 1 PDF riêng, hoặc xoay `90° / 180° / 270°`.
   - **PDF → Ảnh (`pdf_to_img`)**: Xuất từng trang PDF sang **PNG** sắc nét hoặc **JPG** nhẹ dung lượng (200 DPI), xem trước trực tiếp bằng `<img>` và tải từng ảnh hoặc trọn bộ `.ZIP`.

2. **Hỗ trợ ảnh iPhone (`.heic`/`.heif`) & Máy scan TIFF nhiều trang (`validation.py`, `ocr.py`)**:
   - Cài đặt `pillow-heif==1.9.0`, đăng ký lazy qua `ensure_heif_support()` để nhận trực tiếp ảnh chụp từ iPhone (`.heic`, `.heif`).
   - Hỗ trợ đầy đủ `.tif`/`.tiff` nhiều trang qua `ImageSequence.Iterator` (xuất đủ mọi trang lên khổ A4 chuẩn + OCR tiếng Việt).

3. **Hủy tiến trình nặng thật sự (True Subprocess Cancellation — `converter.py`, `ocr.py`, `batch.py`, `webapp.py`)**:
   - Truyền `cancel_event: threading.Event` từ `JobRecord` xuống `LibreOfficeConverter` và `OCRProcessor`.
   - Khi người dùng bấm **Hủy tác vụ**, máy chủ lập tức kết thúc toàn bộ cây tiến trình con (`taskkill /F /T /PID` trên Windows / `proc.kill()` trên Linux), giải phóng ngay CPU, RAM và luồng xử lý.

4. **Bảo mật đa người dùng, Quản trị & Triển khai VPS 24/24 chuẩn Production (`auth.py`, `webapp.py`, `Dockerfile`, `docker-compose.yml`, `Caddyfile`)**:
   - **Khóa quyền sở hữu lô tệp (`_get_authorized_job`)**: Mọi endpoint `/api/jobs/{job_id}/*` kiểm tra `record.user_id == current_user.id` (trả `401`/`403` nếu người khác truy cập lô của tài khoản đã đăng nhập; `Admin` có quyền xem khi cần).
   - **Mở rộng đa người dùng**: Nâng `BoundedJobStore` lên `32` lô (`OFFICEFLOW_MAX_JOBS`), tránh đẩy mất tệp khi nhiều người dùng cùng lúc.
   - **Quản trị an toàn**: Tự khởi tạo tài khoản Admin mặc định (`admin` / `Admin@123`), hiện cảnh báo đỏ trong `#admin` nếu chưa đổi mật khẩu mặc định, bổ sung nút **`Đặt lại MK`** (`POST /api/admin/users/{id}/reset-password`) cấp mật khẩu tạm cho User quên mật khẩu.
   - **Docker & HTTPS sẵn sàng cho VPS**: Bổ sung bộ font tiếng Việt (`fonts-liberation`, `fonts-dejavu-core`, `fonts-noto-core`) vào `Dockerfile`, gắn Volume bền vững `autosuite-data:/data` vào `docker-compose.yml` để giữ trọn tài khoản & lịch sử sau mỗi lần cập nhật, kèm `Caddyfile` (profile `https`) tự cấp chứng chỉ Let's Encrypt miễn phí.

5. **Hoàn thiện UX & Minh bạch trên giao diện (`index.html`, `styles.css`, `app.js` — `?v=10`)**:
   - 8 tab công cụ nhận diện màu riêng, tự xuống hàng cân đối không bao giờ bị cắt.
   - Kiểm tra sẵn `libreoffice_ready` / `ocr_ready` qua `/api/capabilities` để cảnh báo sớm nếu thiếu bộ máy.
   - Chú thích rõ chế độ `PDF → Word` (bố cục ảnh vs OCR sửa chữ), ghi chú bảo mật xóa tệp tạm ở mục Lịch sử `#account`, và dải chân trang tin cậy (Trust Footer).

## 2. Trạng thái kiểm thử & vận hành

- **Kiểm thử tự động**: **42/42 bài kiểm thử PASS** (bao gồm `tests/test_pdf_tools_and_security.py`, `test_auth.py`, `test_webapp.py`, `test_integration_converters.py`, `test_naming_and_validation.py`, `test_phase11_merge_and_doctor.py`, `test_staging_batch_and_reporting.py`, `test_ai_filter_and_cli.py`).
- **Dịch vụ chạy ngầm 24/24 trên máy**: `http://autosuite.localhost:8501` (`daemon_24x7.py` + `Startup\AutoSuite-24x7.vbs`).
- **GitHub Remote**: `https://github.com/DangHuu102/AutoSuite-.git`.
