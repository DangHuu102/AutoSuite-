# HANDOFF — AutoSuite / OfficeFlow (`v1.3.0`)

Cập nhật lần cuối: `2026-12-24`
Production URL: `https://autosuite.expsolution.io`
GitHub Remote: `https://github.com/DangHuu102/AutoSuite-.git` (branch `master`)

## 1. Tổng quan kiến trúc & nâng cấp mới nhất (`v1.3.0`)

1. **Độ tin cậy Backend, Khử Deadlock & Chuẩn hóa Đặc tả gốc (`spec.md` & `contracts/batch-conversion.md`)**:
   - **Khắc phục lỗi self-deadlock & rò rỉ tệp tạm (`webapp.py`)**: Giải phóng `record.lock` trước khi gọi `_store.pop()` khi hủy lô đang chờ; bổ sung cơ chế atomic reader lease (`acquire_lease`/`release_lease`) đồng bộ trên mọi endpoint tải tệp, xem trước, trích chữ, nối tác vụ, ghép PDF và AI để không bao giờ xóa tệp tạm đang phục vụ và tự dọn ngay khi lease cuối kết thúc.
   - **Bảo vệ RAM & tiến trình Linux (`converter.py`, `ocr.py`, `pdf_tools.py`, `pdf_to_word.py`, `webapp.py`)**:
     - Tự dò `tessdata` hệ thống Linux (`/usr/share/tesseract-ocr/{5,4.00,}/tessdata`, `/usr/share/tessdata`) giúp `doctor --strict` và tự xoay trang `--rotate-pages` (OSD) hoạt động đúng trên Ubuntu VPS.
     - Diệt cả nhóm tiến trình POSIX (`start_new_session` + `os.killpg(..., SIGKILL)`) khi timeout; giữ nguyên tùy chọn loại slide ẩn/ghi chú (`FR-010`) khi thử lại `.pptx`/`.ppt`/`.odp`; giới hạn công việc nặng đồng thời qua `_HEAVY_SEM` (`OFFICEFLOW_HEAVY_CONCURRENCY`, mặc định `1` trên Linux).
     - Không đột biến `Image.MAX_IMAGE_PIXELS` toàn cục, chặn ảnh bom pixel (60 MP OCR / 25 MP ký tên & chat / 8 MP ảnh Word), giới hạn 50 khung TIFF và 100 trang tách/xuất ảnh; nén mạnh PDF ghi JPEG ra thư mục tạm thay vì giữ trong RAM; chặn `merge_pdfs` lộ tên hex tạm nội bộ; xóa mật khẩu & ảnh chữ ký khỏi bộ nhớ sau xử lý.
   - **Báo cáo & Đặt tên chuẩn đặc tả (`reporting.py`, `naming.py`, `models.py`, `ai_filter.py`, `doc_chat.py`)**:
     - Mặc định ngôn ngữ OCR là Tiếng Việt (`vie` theo `FR-015`), bắt tên thiết bị Windows có dấu chấm (`CON.1.pdf`), xuất báo cáo `report.json`/`report.csv` chính xác với `succeeded_count`, nhiều đầu ra/nguồn và tên đã chỉnh sửa; tải ZIP nhiều `.xlsx` dùng tên `AutoSuite-Excel.zip`.
     - Đồng bộ khóa AI mã hóa từ Admin DB sang cả `doc_chat` và `ai_filter`; ép buộc `cloud_consent=True` (hoặc `OFFICEFLOW_CLOUD_AI_AUTO=1`) trước khi gửi nội dung tệp đính kèm lên AI trực tuyến; bổ sung `"store": False` cho OpenAI API; khắc phục phân tích `X-Forwarded-For` từ phải sang trái và quyền `0o600` cho `.session_secret`.

2. **Nâng cấp toàn diện Giao diện, Dark Mode, Mobile & Khả năng truy cập (`index.html`, `styles.css`, `app.js` — `?v=30`)**:
   - **Chống chớp sáng & Dark Mode toàn diện**: Thêm `<meta name="color-scheme" content="light dark">` + script chống FOUC; sửa toàn bộ lỗi tương phản trên Dark Mode (bao gồm `#select-preview-output`, `.diag-card`, `.preview-table`, `.stem-input-group`, `.meta-chip`, `.step-pill`, `.btn-outline-cobalt`, `.toast.error`, `.alert-warn`/`.alert-warning`).
   - **Lô hỗn hợp, Retry tệp lỗi & Trùng tên trực tiếp**: Mặc định tách ảnh riêng (`FR-003`) & OCR `vie` (`FR-015`); gắn nhãn loại tệp `.file-type-pill` và chỉ cho sắp xếp/đánh số `Trang N` lên đúng tệp ảnh tham gia ghép; giữ tệp vượt giới hạn `>20` kèm biểu ngữ hướng dẫn chia lô (`SC-007`); gửi kèm tệp không hỗ trợ trong chế độ Tự động để ghi nhận `Bỏ qua` vào Outcome Strip & báo cáo; nút **↻ Thử lại tệp lỗi (N)** giữ nguyên kết quả đã xong; phát hiện trùng tên trực tiếp trên màn hình tải xuống + đồng bộ bộ chọn Xem trước/Hỏi đáp/`.TXT`.
   - **AI gợi ý tên, Chống lỗi Sticky Preview & Bảo vệ dữ liệu**: Sửa lỗi dính ẩn `#drawer-preview` sau khi xuất `.xlsx`; mở `#drawer-ai` (thu gọn mặc định) cho mọi người dùng trên lô PDF kèm nút **Áp dụng tệp này** cho từng tệp; thêm hộp xác nhận gửi tệp đính kèm lên AI trực tuyến trong khung chat nổi; bỏ chuỗi mật khẩu mặc định khỏi giao diện quản trị; tự xóa ô mật khẩu/watermark/page-plan khi Xóa hết hoặc Đăng xuất; sửa bố cục Mobile `≤680px` không tràn ngang và bổ sung `:focus-visible` / ARIA / điều khiển bàn phím.

## 2. Trạng thái kiểm thử
- **Unit & Integration Tests**: **84/84 tests PASS** trên toàn bộ 15 bộ kiểm thử (`python -m unittest discover -s tests -v`), bao gồm LibreOffice thật, OCRmyPDF thật, cô lập DB cho `test_webapp.py`, kiểm tra toàn bộ DOM ID (`test_frontend_dom_ids_exist_in_index_html`) và bộ hồi quy v1.3.0 (`test_v130_leases_report_metrics_ai_sync_and_consent_gate`).
- **Live Browser & Production QA**: Đã kiểm chứng trên Desktop (`1280×800`), Dark Mode, Mobile (`390×844` không tràn ngang), lô hỗn hợp 3 tệp, cảnh báo trùng tên, `0` lỗi console; đã triển khai và kiểm chứng trực tiếp trên `https://autosuite.expsolution.io`.
