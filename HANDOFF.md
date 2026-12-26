# HANDOFF — AutoSuite / OfficeFlow (`v2.0.0`)

Cập nhật lần cuối: `2026-12-26`
Production URL: `https://autosuite.expsolution.io`
GitHub Remote: `https://github.com/DangHuu102/AutoSuite-.git` (branch `master`)

## 1. Tổng quan nâng cấp mới nhất (`v2.0.0` — "Swiss Studio & Obsidian Craft" UI Redesign)

1. **Tái thiết kế toàn diện Giao diện đối chiếu với iLovePDF, Smallpdf, Adobe Acrobat Web & Linear/Stripe (`index.html`, `styles.css`, `app.js` — `?v=33`)**:
   - **Typography & Strict CSP (`webapp.py`)**: Tích hợp Google Fonts **`Be Vietnam Pro`** (`400–800`, `display=swap`) với tracking tiêu đề `-0.038em`, `text-wrap: balance`, cập nhật `_CSP_HEADER` cho phép `https://fonts.googleapis.com` (`style-src`) và `https://fonts.gstatic.com` (`font-src`) trong khi vẫn giữ nguyên `script-src 'self' https://static.cloudflareinsights.com` (0 inline `<script>`, 0 vi phạm CSP).
   - **Kiến trúc Trang chủ chuẩn chuyển đổi cao**: Hero mở toàn khổ không khung hộp kèm ánh sáng radial aurora dịu nhẹ; **đưa Lưới 13 công cụ 4 cột lên ngay màn hình đầu tiên (Above the Fold)** giống iLovePDF/Smallpdf (3 hàng × 4 thẻ đối xứng + 1 banner Trợ lý AI toàn khổ), tiếp nối bằng cửa sổ **AI Studio Showcase** (chrome 3 chấm, nhãn trích dẫn `[Trang 2]` / `[Trang 4]` / `[Trang 9]`), dải quy trình 3 bước và banner CTA.
   - **100% Biểu tượng SVG Đồng nhất (0 Emoji OS)**: Thay toàn bộ emoji hệ điều hành (`🌙`, `☀️`, `✨`, `🔒`, `⚡`, `🇻🇳`, `👁`, `📎`, `🗑`, `💬`, `⬇`) bằng bộ Inline SVG Lucide-style sắc nét trên cả Windows/macOS/Mobile.
   - **Hệ thống Design System Token-First Light & Obsidian Dark**: Tái cấu trúc `styles.css` từ 5.591 dòng xuống còn ~1.180 dòng (**giảm 79% kích thước**), kết hợp **Swiss Alabaster Light Mode** và **Linear-grade Obsidian Dark Mode** (`#080c14` → `#0f1523` → `#151e30` kèm viền hairline `rgba(255,255,255,0.08)` và bảng màu jewel-tone cho toàn bộ 13 công cụ).
   - **Workspace Dropzone & Popover 2 cột Công cụ PDF**: Dropzone nền lưới chấm kiến trúc (dot-grid) thích ứng tối hoàn hảo, bổ sung 6 chip định dạng (`DOCX`, `XLSX`, `PPTX`, `PDF`, `PNG/JPG`, `HEIC`), **Popover 2 cột Công cụ PDF** có icon + mô tả ngắn, Studio Auth card có logo emblem & SVG mắt mật khẩu, và Floating AI Chat obsidian-indigo gọn đẹp trên Mobile `390×844` (topbar 1 hàng gọn gàng, 0px tràn ngang).

2. **Kế thừa trọn vẹn nền tảng Động cơ Tài liệu, Bảo mật & Ổn định VPS (`v1.4.0`)**:
   - Đầy đủ 13 công cụ (Tự động, Office→PDF, PDF→Word, Scan/OCR→PDF A4, Ghép, Nén, Tách/Xoay trực quan, PDF→Ảnh, Khóa/Mở AES-256, Đóng dấu/Số trang, Ký điện tử HiDPI, PDF→Excel chuẩn số Việt Nam + xem trước bảng, và Trợ lý AI hỏi đáp có trích dẫn trang).
   - Bảo mật đầy đủ: HTTP Security Headers + Strict CSP, Streaming `BodySizeLimitMiddleware` 413, chống ZIP-bomb OOXML, chặn SSRF DNS/IPv4-mapped IPv6, STARTTLS fail-closed, mã hóa API key AI, giao dịch OTP nguyên tử, `<dialog id="app-modal">` thay 100% hộp thoại trình duyệt.

## 2. Trạng thái kiểm thử & Triển khai
- **Unit & Integration Tests**: **93/93 tests PASS** trên toàn bộ 16 bộ kiểm thử (`python -m unittest discover -s tests -v`), bao gồm kiểm tra toàn bộ DOM ID (`test_frontend_dom_ids_exist_in_index_html`), Strict CSP (`test_security_headers_csp_and_streaming_body_limit_413`), LibreOffice thật và OCRmyPDF thật.
- **Visual & Responsive Browser QA**: Đã kiểm chứng toàn diện Desktop Light (`1366×900`), Desktop Obsidian Dark (`1366×900`), AI Studio Showcase, Studio Auth, Authenticated Workspace + Popover 2 cột, Mobile `390×844` + Floating AI Chat với **0 lỗi console, 0 lỗi CSP, 0 lỗi 4xx/5xx, 0px tràn ngang**.
- **Production VPS (`k24-vm1`)**: Đã push lên `origin/master`, pull & restart `autosuite.service` và xác minh trực tiếp trên `https://autosuite.expsolution.io`.
