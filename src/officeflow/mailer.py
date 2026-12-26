"""Lightweight Gmail / SMTP mailer for AutoSuite OTP verification & password reset.

Uses Python standard library only (`smtplib`, `ssl`, `email.message`) so RAM stays minimal.
"""

from __future__ import annotations

from dataclasses import dataclass
from email.message import EmailMessage
import os
import smtplib
import socket
import ssl
from typing import Any


class MailDeliveryError(RuntimeError):
    """Raised when sending an email fails with a user-friendly Vietnamese message."""


@dataclass(slots=True)
class SmtpConfig:
    host: str = "smtp.gmail.com"
    port: int = 587
    username: str = ""
    password: str = ""
    from_name: str = "AutoSuite"

    @property
    def configured(self) -> bool:
        return bool(self.host.strip() and self.username.strip() and self.password.strip())

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "configured": self.configured,
            "host": self.host,
            "port": self.port,
            "username": self.username,
            "has_password": bool(self.password),
            "from_name": self.from_name,
        }


def resolve_smtp_config(repo: Any | None = None, decryptor: Any | None = None) -> SmtpConfig:
    """Resolve SMTP settings from SQLite app_settings first, then environment variables."""
    db_host = repo.get_setting("smtp_host", "") if repo is not None else ""
    db_port = repo.get_setting("smtp_port", "") if repo is not None else ""
    db_user = repo.get_setting("smtp_user", "") if repo is not None else ""
    db_pass_raw = repo.get_setting("smtp_pass", "") if repo is not None else ""
    db_pass = decryptor(db_pass_raw) if (db_pass_raw and callable(decryptor)) else db_pass_raw
    db_name = repo.get_setting("smtp_from_name", "") if repo is not None else ""

    host = (
        db_host
        or os.environ.get("OFFICEFLOW_SMTP_HOST")
        or os.environ.get("SMTP_HOST")
        or "smtp.gmail.com"
    ).strip()

    raw_port = (
        db_port
        or os.environ.get("OFFICEFLOW_SMTP_PORT")
        or os.environ.get("SMTP_PORT")
        or "587"
    ).strip()
    try:
        port = int(raw_port)
        if port < 1 or port > 65535:
            port = 587
    except ValueError:
        port = 587

    username = (
        db_user
        or os.environ.get("OFFICEFLOW_SMTP_USER")
        or os.environ.get("SMTP_USER")
        or ""
    ).strip()

    raw_pass = (
        db_pass
        or os.environ.get("OFFICEFLOW_SMTP_PASS")
        or os.environ.get("SMTP_PASS")
        or ""
    ).strip()
    # Gmail App Passwords are often pasted with spaces (e.g., "abcd efgh ijkl mnop")
    password = "".join(raw_pass.split()) if "gmail" in host.lower() else raw_pass

    from_name = (
        db_name
        or os.environ.get("OFFICEFLOW_SMTP_FROM_NAME")
        or "AutoSuite"
    ).strip()[:60] or "AutoSuite"

    return SmtpConfig(
        host=host,
        port=port,
        username=username,
        password=password,
        from_name=from_name,
    )


def _format_from_header(config: SmtpConfig) -> str:
    from email.utils import formataddr

    clean_name = "".join(ch for ch in (config.from_name or "AutoSuite") if ch not in ("\r", "\n")).strip()
    clean_user = "".join(ch for ch in (config.username or "") if ch not in ("\r", "\n")).strip()
    return formataddr((clean_name or "AutoSuite", clean_user))


def _assert_safe_smtp_host(host: str) -> None:
    import ipaddress

    clean = (host or "").strip().rstrip(".").lower()
    if not clean or clean in {"localhost", "ip6-localhost", "metadata.google.internal"} or clean.endswith(".local"):
        raise MailDeliveryError("Máy chủ SMTP không hợp lệ (không chấp nhận địa chỉ nội bộ/localhost).")
    try:
        infos = socket.getaddrinfo(clean, None, type=socket.SOCK_STREAM)
    except OSError:
        return
    for info in infos:
        raw_ip = info[4][0].split("%", 1)[0]
        try:
            ip = ipaddress.ip_address(raw_ip)
            if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
                ip = ip.ipv4_mapped
            if not ip.is_global:
                raise MailDeliveryError(
                    "Máy chủ SMTP phân giải về địa chỉ IP nội bộ/riêng tư và đã bị chặn vì lý do bảo mật."
                )
        except ValueError:
            continue


def _send_message(config: SmtpConfig, msg: EmailMessage, timeout: float = 15.0) -> None:
    if not config.configured:
        raise MailDeliveryError(
            "Máy chủ chưa cấu hình Gmail SMTP để gửi mã OTP. "
            "Quản trị viên hãy vào mục Quản trị → Cấu hình Gmail gửi OTP để thiết lập."
        )

    _assert_safe_smtp_host(config.host)
    ssl_ctx = ssl.create_default_context()
    try:
        if config.port == 465:
            with smtplib.SMTP_SSL(config.host, config.port, timeout=timeout, context=ssl_ctx) as srv:
                srv.login(config.username, config.password)
                srv.send_message(msg)
        else:
            with smtplib.SMTP(config.host, config.port, timeout=timeout) as srv:
                srv.ehlo()
                if not srv.has_extn("starttls"):
                    raise MailDeliveryError(
                        "Máy chủ SMTP không hỗ trợ mã hóa STARTTLS (từ chối đăng nhập không mã hóa)."
                    )
                srv.starttls(context=ssl_ctx)
                srv.ehlo()
                srv.login(config.username, config.password)
                srv.send_message(msg)
    except MailDeliveryError:
        raise
    except smtplib.SMTPAuthenticationError as exc:
        raise MailDeliveryError(
            "Sai tài khoản Gmail hoặc Mật khẩu ứng dụng (App Password). "
            "Lưu ý: Google yêu cầu dùng Mật khẩu ứng dụng 16 ký tự, không phải mật khẩu Gmail thường."
        ) from exc
    except (smtplib.SMTPConnectError, socket.timeout, TimeoutError, OSError) as exc:
        raise MailDeliveryError(
            f"Không thể kết nối máy chủ gửi mail ({config.host}:{config.port}). "
            "Hãy kiểm tra mạng internet hoặc cổng SMTP (587 / 465)."
        ) from exc
    except smtplib.SMTPException as exc:
        raise MailDeliveryError(
            "Gửi email thất bại từ máy chủ SMTP. Hãy kiểm tra địa chỉ người nhận và cấu hình gửi thư."
        ) from exc


def _build_otp_message(
    config: SmtpConfig,
    to_email: str,
    code: str,
    purpose: str,
    ttl_minutes: int = 10,
) -> EmailMessage:
    is_reset = purpose == "reset"
    title = "Đặt lại mật khẩu AutoSuite" if is_reset else "Xác minh đăng ký tài khoản AutoSuite"
    intro = (
        "Bạn vừa yêu cầu đặt lại mật khẩu tài khoản AutoSuite. "
        "Hãy nhập mã OTP bên dưới để tạo mật khẩu mới:"
        if is_reset
        else "Cảm ơn bạn đã đăng ký AutoSuite. Hãy nhập mã xác minh OTP bên dưới để hoàn tất tạo tài khoản:"
    )

    msg = EmailMessage()
    msg["Subject"] = f"[{code}] {title}"
    msg["From"] = _format_from_header(config)
    msg["To"] = "".join(ch for ch in (to_email or "") if ch not in ("\r", "\n")).strip()

    plain_body = (
        f"{title}\n\n"
        f"{intro}\n\n"
        f"MÃ XÁC MINH OTP: {code}\n\n"
        f"Mã có hiệu lực trong {ttl_minutes} phút và chỉ sử dụng 1 lần.\n"
        f"Nếu bạn không thực hiện yêu cầu này, vui lòng bỏ qua email này."
    )
    html_body = f"""\
<!doctype html>
<html lang="vi">
<body style="margin:0;padding:24px;background:#f8fafc;font-family:'Segoe UI',Arial,sans-serif;color:#0f172a;">
  <div style="max-width:480px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;border-radius:14px;padding:28px;">
    <div style="font-size:18px;font-weight:700;color:#2563eb;margin-bottom:8px;">AutoSuite</div>
    <h2 style="margin:0 0 12px;font-size:20px;color:#0f172a;">{title}</h2>
    <p style="margin:0 0 20px;font-size:14px;line-height:1.6;color:#334155;">{intro}</p>
    <div style="text-align:center;background:#eff6ff;border:1.5px dashed #93c5fd;border-radius:12px;padding:18px 12px;margin:0 0 20px;">
      <div style="font-size:32px;font-weight:800;letter-spacing:8px;color:#1d4ed8;font-family:Consolas,monospace;">{code}</div>
    </div>
    <p style="margin:0 0 8px;font-size:13px;color:#475569;">
      • Mã có hiệu lực trong <strong>{ttl_minutes} phút</strong> và chỉ dùng 1 lần.<br>
      • Tuyệt đối không chia sẻ mã này cho người khác.
    </p>
    <hr style="border:none;border-top:1px solid #e2e8f0;margin:20px 0 12px;">
    <p style="margin:0;font-size:12px;color:#94a3b8;">
      Nếu bạn không yêu cầu thao tác này, hãy bỏ qua email này.
    </p>
  </div>
</body>
</html>
"""
    msg.set_content(plain_body)
    msg.add_alternative(html_body, subtype="html")
    return msg


def send_otp_email(
    config: SmtpConfig,
    to_email: str,
    code: str,
    purpose: str = "register",
    ttl_minutes: int = 10,
) -> None:
    msg = _build_otp_message(config, to_email, code, purpose, ttl_minutes=ttl_minutes)
    _send_message(config, msg)


def send_test_email(config: SmtpConfig, to_email: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = "AutoSuite — Kiểm tra kết nối gửi mã OTP thành công"
    msg["From"] = _format_from_header(config)
    msg["To"] = "".join(ch for ch in (to_email or "") if ch not in ("\r", "\n")).strip()
    msg.set_content(
        "Xin chúc mừng! Cấu hình Gmail SMTP trên AutoSuite đã hoạt động bình thường.\n"
        "Hệ thống đã sẵn sàng gửi mã xác minh OTP đăng ký và đặt lại mật khẩu cho người dùng."
    )
    _send_message(config, msg)
