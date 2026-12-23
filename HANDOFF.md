# HANDOFF — AutoSuite / OfficeFlow (`v1.2.0`)

Cập nhật lần cuối: `2026-12-24`
Production URL: `https://autosuite.expsolution.io`
GitHub Remote: `https://github.com/DangHuu102/AutoSuite-.git` (branch `master`)

## 1. Tổng quan kiến trúc & tính năng hiện tại (`v1.2.0`)

1. **Đáp ứng đầy đủ đặc tả gốc (`specs/001-office-to-pdf-batch/spec.md` & `contracts/batch-conversion.md`)**:
   - **Preflight minh bạch (US2 / FR-004 / FR-005)**: Hiển thị tên đầu ra dự kiến (`→ Dự kiến: ...`) và gắn nhãn cảnh báo trùng tên ngay trên danh sách tệp trước khi chạy; kiểm tra tệp tồn tại thật trong thư mục đích (`showDirectoryPicker`) để **không bao giờ ghi đè âm thầm** tệp có sẵn trên ổ đĩa.
   - **Tổng kết lô rõ ràng (US3 / FR-011)**: Dải thống kê `Tổng tệp nguồn · Thành công · Lỗi · Bỏ qua` kèm xuất báo cáo `CSV` (BOM UTF-8, chống formula injection) và `JSON` không lưu nội dung tài liệu.
   - **Kiểm soát bản tạm & OCR an toàn (US2-4 / FR-008 / FR-014 / FR-015)**: Nút **🗑 Hủy lô & xóa bản tạm** xóa tức thì staging trên máy chủ; cảnh báo rõ khi OCR không tìm thấy chữ (`searchable_text === false`); chặn sớm PDF có **chữ ký số** (`_has_digital_signature`) trước khi OCR để không làm hỏng chữ ký số.
   - **Gợi ý AI có xác nhận của người dùng (US5 / FR-018)**: Hộp kiểm `#chk-ai-reviewed` bắt buộc người dùng xác nhận đã xem gợi ý giữ/bỏ qua và tên đề xuất trước khi áp dụng.

2. **Bộ 13 công cụ chuyển đổi & xử lý tài liệu (`converter.py`, `ocr.py`, `pdf_to_word.py`, `pdf_tools.py`)**:
   - Word/Excel/PowerPoint/RTF/ODF → PDF chuẩn (LibreOffice headless, bỏ slide ẩn/ghi chú).
   - PDF → Word (`.docx`) giữ bố cục hoặc OCR sửa chữ; PDF → Excel (`.xlsx`, zero-dep OOXML).
   - Scan / Ảnh (PNG/JPG/WEBP/HEIC/TIFF nhiều trang) → PDF chuẩn A4 có lớp chữ OCR tiếng Việt/Anh.
   - Ghép PDF/Ảnh, Nén PDF, Tách/Xoay/Sắp xếp trang trực quan bằng ảnh thu nhỏ (`POST /api/pdf/thumbnails`), PDF → Ảnh 200 DPI, Khóa/Mở mật khẩu AES-256 (đã sửa lỗi preflight `unlock_pdf` trong `batch.py`), Đóng dấu & Đánh số trang, Ký điện tử PDF (vẽ tay + Hoàn tác, gõ tên, tải ảnh con dấu, xem trước vị trí A4).

3. **Trợ lý AI chống lặp & Quản trị bảo mật (`doc_chat.py`, `auth.py`, `webapp.py`)**:
   - Chống lặp từ/cụm từ theo thời gian thực (`_guard_repetition_stream`, `repeat_penalty`, khử lặp dòng tài liệu, chống lặp hội thoại).
   - Xác thực SQLite + RBAC (`Admin` / `User`), chặn email rác/sai chính tả, OTP 6 số qua Gmail SMTP (mã hóa `enc1$`), và **Cấu hình Trợ lý AI trực tuyến (Gemini / Groq / OpenAI)** mã hóa trong DB kèm chống SSRF ngay trong `#view-admin`.
   - Gia cố VPS `k24-vm1` (`autosuite.service`): `OFFICEFLOW_REQUIRE_AUTH=1`, `OFFICEFLOW_REQUIRE_EMAIL_OTP=1`, `OFFICEFLOW_MAX_JOBS=16`, `MemoryMax=900M` (~26 MB RAM chạy thực tế).

## 2. Trạng thái kiểm thử
- **Unit & Integration Tests**: Toàn bộ 8 bộ test chính (`test_v11_features`, `test_v10_pain_points`, `test_v09_pain_points`, `test_v08_pain_points`, `test_email_otp`, `test_auth`, `test_v07_pain_points`, `test_doc_chat`) + các bộ cốt lõi (`test_naming_and_validation`, `test_staging_batch_and_reporting`, `test_ai_filter_and_cli`, `test_pdf_tools_and_security`) đều xanh.
- **Live Browser & HTTPS Production QA**: 0 lỗi console ở cả Chế độ Sáng & Tối, đã kiểm chứng trên `https://autosuite.expsolution.io`.
