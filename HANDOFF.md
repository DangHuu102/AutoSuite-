# HANDOFF — AutoSuite / OfficeFlow (`v1.4.0`)

Cập nhật lần cuối: `2026-12-26`
Production URL: `https://autosuite.expsolution.io`
GitHub Remote: `https://github.com/DangHuu102/AutoSuite-.git` (branch `master`)

## 1. Tổng quan nâng cấp mới nhất (`v1.4.0`)

1. **Chỉnh sửa chuyên sâu Bộ máy Xử lý Tài liệu (`pdf_tools.py`, `pdf_to_word.py`, `ocr.py`, `converter.py`, `batch.py`, `staging.py`, `naming.py`)**:
   - **Ký điện tử & Đóng dấu trên trang PDF xoay (`/Rotate 90/180/270`)**: Tự động chuẩn hóa góc xoay qua `_normalize_page_rotation()` trước khi đặt chữ ký/dấu chìm; giữ hướng EXIF cho ảnh chữ ký (`ImageOps.exif_transpose`), tự co cỡ chữ dấu chìm theo đường chéo trang và dò thêm font tiếng Việt Linux (`Noto Sans`, `DejaVu`, `fc-match`).
   - **PDF → Excel (`.xlsx`) chuẩn số liệu Việt Nam & Xem trước bảng trực tiếp**: Không còn làm sai lệch 1.000× các số có dấu chấm phân tách nghìn kiểu Việt (`"1.500"`, `"25.000"`), lọc sạch ký tự UTF-16 surrogate/control cấm của XML, cắt ô tối đa 32.767 ký tự, xử lý tên sheet an toàn và trả `preview_blocks` cho phép xem trước bảng Excel trực tiếp trên web.
   - **Bảo toàn dữ liệu & chống lỗi biên**: `commit_staged_pdf` giữ đúng đuôi `.xlsx`/`.docx`/`.png`/`.jpg`; từ chối `page_plan` rỗng/lỗi định dạng thay vì lặng lẽ xuất toàn bộ trang; giữ token ngắn có nghĩa (`50%`, `1/2`, `$5`, `A+`, `N/A`, `#1`) trong OCR; nhận diện PDF scan có watermark 1 từ; bảo toàn khoảng trắng mật khẩu & bookmark/outline khi Khóa/Mở PDF (`writer.append(reader)`); sửa đọc DPI kiểu `IFDRational` của TIFF & ảnh 16-bit đen; sửa khóa `_TEMPLATE_PROFILE_LOCK` khi khởi tạo profile LibreOffice và tránh nhận nhầm lỗi mật khẩu theo tên tệp nguồn.

2. **Tăng cường Bảo mật, Chống DoS & Vận hành VPS 24/7 (`webapp.py`, `auth.py`, `doc_chat.py`, `mailer.py`, `ai_filter.py`)**:
   - **HTTP Security Headers & Strict CSP**: Bổ sung `Content-Security-Policy` với `script-src 'self'` (tách script chống FOUC ra `/static/theme-init.js?v=32`, không còn inline `<script>`), `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy`, `Permissions-Policy`, `Strict-Transport-Security` (HTTPS).
   - **Streaming Body-Size Limiter (`BodySizeLimitMiddleware`) & Chống OOM/DoS**: Chặn sớm HTTP `413` cho JSON API (`> 256 KB`) và luồng multipart quá cỡ ngay cả khi không có `Content-Length`; chống ZIP-bomb OOXML (`.pptx`/`.xlsx` giới hạn tổng 25 MB giải nén + `.docx` media tối đa 10 MB theo whitelist định dạng ảnh); giới hạn & chống trùng ID khi ghép PDF đầu ra (tránh cạn kiệt file descriptor); đưa OCR chat & dựng thumbnail PDF qua `_HEAVY_SEM`.
   - **Bảo mật Xác thực, SSRF, SMTP & AI**:
     - Chặn SSRF qua IPv4-mapped IPv6 (`[::ffff:127.0.0.1]`), userinfo/query, đuôi `.local`/`.internal` và độ phân giải DNS nội bộ (khắc phục lỗi `except ValueError` nuốt `ValidationError` trong `auth.py`); chặn đổi `base_url` AI sang host mới khi không nhập lại `api_key` (ngăn rò rỉ khóa cũ).
     - `mailer.py` từ chối hạ cấp plaintext nếu SMTP không hỗ trợ `STARTTLS`, kiểm tra IP công khai trước khi kết nối và lọc CR/LF header.
     - Tạo `.session_secret` nguyên tử với quyền `0o600` trên POSIX; dùng giao dịch `BEGIN IMMEDIATE` chống race condition cho OTP và bảo vệ Admin cuối cùng; kiểm tra trùng username/email trước khi tiêu thụ OTP đăng ký; dọn OTP hết hạn định kỳ và tắt tác vụ sạch khi restart service.
     - Bộ lọc lặp từ tuyến tính không backtracking trong `doc_chat.py` (kèm trần 24.000 ký tự & hạn thời gian stream), giữ nguyên `<document_excerpt>` khi rút gọn prompt, và `ai_filter.py` hỗ trợ đúng endpoint `/chat/completions` cho Gemini/Groq.

3. **Hoàn thiện Trải nghiệm 13 Công cụ, Modal tùy biến & Mobile (`index.html`, `styles.css`, `app.js`, `theme-init.js` — `?v=32`)**:
   - **Modal trong trang `<dialog id="app-modal">`**: Thay thế 100% `window.prompt`/`window.confirm`/`window.alert` (đặt mật khẩu nối tiếp có che ký tự + nút mắt 👁, đóng dấu + số trang, xác nhận hủy/xóa, và hộp thoại mật khẩu tạm Admin có nút **📋 Sao chép** 1 chạm).
   - **Xem trước `.xlsx` & Sửa tương phản Dark Mode**: Bật xem trước bảng Excel trực tiếp trong `#drawer-preview` với cuộn ngang an toàn; sửa dứt điểm tiêu đề `.preview-table tr:first-child td`, nút gỡ tệp `.fchat-detach-btn` và khung lỗi `.chat-bubble.error` trong Dark Mode.
   - **Sắp xếp trang trực quan & Ký điện tử HiDPI**: Chặn xuất khi bỏ chọn 0 trang; tự giữ nguyên các trang sau trang 36 khi PDF dài > 36 trang; làm mờ ô nhập thủ công khi đang dùng lưới trực quan; nâng cấp `#sign-canvas` theo `devicePixelRatio`, tự co cỡ chữ tên dài và kiểm soát dung lượng/tự thu nhỏ ảnh con dấu tải lên.
   - **Chatbot AI nổi & Hoàn thiện Mobile**: Ẩn nút FAB khi mở khung chat trên Mobile `≤640px` kèm lề trái/phải cân đối, cuộn ngang chip gợi ý, cuộn thông minh khi đang stream, tự gỡ `doc_id` hết hạn (404), khôi phục câu hỏi khi lỗi mạng; nút hiện/ẩn mật khẩu PDF; thẻ mở tab mới thân thiện trên Mobile thay cho iframe PDF; giữ chế độ đang dùng khi bấm chuyển tệp khác và hiển thị trạng thái rỗng khi tìm kiếm lịch sử/người dùng.

## 2. Trạng thái kiểm thử & Triển khai
- **Unit & Integration Tests**: **93/93 tests PASS** trên toàn bộ 16 bộ kiểm thử (`python -m unittest discover -s tests -v`), bao gồm bộ hồi quy mới `tests/test_v14_pain_points.py`, kiểm tra toàn bộ DOM ID, LibreOffice thật và OCRmyPDF thật.
- **Live Authenticated Browser QA**: Đã kiểm chứng 7/7 luồng sau đăng nhập (CSP/Login, PDF → Excel & xem trước bảng Dark Mode, `<dialog id="app-modal">`, Sắp xếp trang PDF & Khóa nối tiếp, Ký điện tử HiDPI & Gõ tên, Quản trị & Mật khẩu tạm sao chép, Mobile `390×844` Dark Mode & Chatbot AI) với **0 lỗi console, 0 lỗi CSP, 0 lỗi trang, 0 lỗi 4xx/5xx**.
- **Production VPS (`k24-vm1`)**: Đã push lên `origin/master`, pull & restart `autosuite.service` và kiểm chứng trực tiếp tại `https://autosuite.expsolution.io`.
