"""Layered Authentication, Authorization (RBAC), and User History module for AutoSuite.

Follows clean layered MVC principles:
- Domain Models: UserEntity, ConversionHistoryEntity
- Input Models (DTOs with validation): RegisterInputModel, LoginInputModel, ChangePasswordInputModel
- View Models: UserViewModel (never exposes password hashes)
- Repository: AuthRepository (SQLite WAL, zero external DB dependencies, < 2 MB RAM)
- Service + Cookie Auth: scrypt password hashing + HMAC-SHA256 signed HttpOnly cookies
  with Sliding Expiration (2 hours default, 7 days with Remember Me).
"""

from __future__ import annotations

import base64
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
from typing import Any

COOKIE_NAME = "autosuite_session"
SESSION_TTL_DEFAULT = 2 * 60 * 60       # 2 hours (matches sliding cookie convention)
SESSION_TTL_REMEMBER = 7 * 24 * 60 * 60 # 7 days when Remember Me is checked
VALID_ROLES = frozenset({"User", "Admin"})
OTP_TTL_SECONDS = 10 * 60               # 10 minutes
OTP_RESEND_COOLDOWN = 60                # 60 seconds between sends
OTP_MAX_ATTEMPTS = 5
VALID_OTP_PURPOSES = frozenset({"register", "reset"})
_OTP_CODE_RE = re.compile(r"^\d{6}$")

_EMAIL_RE = re.compile(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$")
_USERNAME_RE = re.compile(r"^[\w.\-\u00C0-\u1EF9 ]{3,40}$", re.UNICODE)

_DISPOSABLE_EMAIL_DOMAINS = frozenset({
    "10minutemail.com",
    "10minutemail.net",
    "burnermail.io",
    "dispostable.com",
    "emailondeck.com",
    "fakeinbox.com",
    "getnada.com",
    "guerrillamail.com",
    "guerrillamail.info",
    "guerrillamail.net",
    "guerrillamail.org",
    "maildrop.cc",
    "mailinator.com",
    "mailnesia.com",
    "mintemail.com",
    "mohmal.com",
    "sharklasers.com",
    "temp-mail.io",
    "temp-mail.org",
    "tempmail.com",
    "tempmail.net",
    "tempmailo.com",
    "throwawaymail.com",
    "trashmail.com",
    "yopmail.com",
    "yopmail.fr",
    "yopmail.net",
})

_EMAIL_DOMAIN_TYPOS = {
    "gmai.com": "gmail.com",
    "gmal.com": "gmail.com",
    "gmial.com": "gmail.com",
    "gamil.com": "gmail.com",
    "gnail.com": "gmail.com",
    "gmail.con": "gmail.com",
    "gmail.co": "gmail.com",
    "gmail.cm": "gmail.com",
    "gmail.om": "gmail.com",
    "yaho.com": "yahoo.com",
    "yahoo.con": "yahoo.com",
    "outlok.com": "outlook.com",
    "outloo.com": "outlook.com",
    "hotmal.com": "hotmail.com",
    "hotmai.com": "hotmail.com",
}


def validate_registration_email(email: str) -> str | None:
    """Return a Vietnamese error message if a registration email is invalid, typo'd, or disposable."""
    if not email:
        return "Vui lòng nhập địa chỉ email."
    if len(email) > 120 or not _EMAIL_RE.match(email):
        return "Địa chỉ email không hợp lệ."
    local, domain = email.rsplit("@", 1)
    if (
        not local
        or local.startswith(".")
        or local.endswith(".")
        or ".." in local
        or ".." in domain
        or domain.startswith("-")
        or domain.endswith("-")
    ):
        return "Địa chỉ email không đúng định dạng."
    if domain in _EMAIL_DOMAIN_TYPOS:
        suggested = _EMAIL_DOMAIN_TYPOS[domain]
        return f"Tên miền @{domain} có vẻ bị gõ nhầm — có phải bạn muốn nhập @{suggested}?"
    if domain in _DISPOSABLE_EMAIL_DOMAINS or any(
        domain.endswith(f".{d}") for d in _DISPOSABLE_EMAIL_DOMAINS
    ):
        return "Không chấp nhận email ảo / email dùng một lần. Vui lòng dùng địa chỉ email thật."
    return None


def _default_data_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / "OfficeFlow"
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".local" / "share")
    return base / "officeflow"


def resolve_db_path() -> Path:
    custom = os.environ.get("OFFICEFLOW_DB_PATH", "").strip()
    if custom:
        return Path(custom).expanduser()
    return _default_data_dir() / "autosuite.db"


# ---------------------------------------------------------------------------
# 1. Domain Models & View Models
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class UserEntity:
    id: int
    username: str
    email: str
    password_hash: str
    role: str
    created_at: str
    is_disabled: bool = False
    email_verified: bool = False
    token_version: int = 1


@dataclass(slots=True)
class UserViewModel:
    id: int
    username: str
    email: str
    role: str
    created_at: str
    is_disabled: bool = False
    email_verified: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "username": self.username,
            "email": self.email,
            "role": self.role,
            "created_at": self.created_at,
            "is_disabled": self.is_disabled,
            "email_verified": self.email_verified,
        }

    @classmethod
    def from_entity(cls, entity: UserEntity) -> "UserViewModel":
        return cls(
            id=entity.id,
            username=entity.username,
            email=entity.email,
            role=entity.role,
            created_at=entity.created_at,
            is_disabled=entity.is_disabled,
            email_verified=entity.email_verified,
        )


@dataclass(slots=True)
class ConversionHistoryEntity:
    id: int
    user_id: int
    job_id: str
    target_format: str
    file_count: int
    summary_names: str
    total_bytes: int
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "job_id": self.job_id,
            "target_format": self.target_format,
            "file_count": self.file_count,
            "summary_names": self.summary_names,
            "total_bytes": self.total_bytes,
            "created_at": self.created_at,
        }


# ---------------------------------------------------------------------------
# 2. Input Models (Binding & Validation DTOs)
# ---------------------------------------------------------------------------


class ValidationError(ValueError):
    """Carries field-level validation errors similar to ASP.NET ModelState."""

    def __init__(self, message: str, field_errors: dict[str, str] | None = None) -> None:
        super().__init__(message)
        self.field_errors = field_errors or {}


@dataclass(slots=True)
class RegisterInputModel:
    username: str
    email: str
    password: str
    confirm_password: str
    otp_code: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RegisterInputModel":
        username = str(data.get("username") or "").strip()
        email = str(data.get("email") or "").strip().lower()
        password = str(data.get("password") or "")
        confirm = str(data.get("confirm_password") or "")
        otp_code = "".join(str(data.get("otp_code") or "").split())

        errors: dict[str, str] = {}
        if not username:
            errors["username"] = "Vui lòng nhập tên người dùng."
        elif len(username) < 3 or len(username) > 40:
            errors["username"] = "Tên người dùng phải từ 3 đến 40 ký tự."
        elif not _USERNAME_RE.match(username):
            errors["username"] = "Tên người dùng chỉ gồm chữ, số, dấu cách, gạch ngang hoặc gạch dưới."

        email_err = validate_registration_email(email)
        if email_err:
            errors["email"] = email_err

        if not password:
            errors["password"] = "Vui lòng nhập mật khẩu."
        elif len(password) < 6 or len(password) > 100:
            errors["password"] = "Mật khẩu phải từ 6 đến 100 ký tự."

        if confirm != password:
            errors["confirm_password"] = "Mật khẩu xác nhận không khớp."

        if errors:
            first_msg = next(iter(errors.values()))
            raise ValidationError(first_msg, errors)

        return cls(
            username=username,
            email=email,
            password=password,
            confirm_password=confirm,
            otp_code=otp_code,
        )


@dataclass(slots=True)
class LoginInputModel:
    identifier: str  # Email or Username
    password: str
    remember_me: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LoginInputModel":
        identifier = str(data.get("identifier") or data.get("email") or data.get("username") or "").strip()
        password = str(data.get("password") or "")
        remember_me = bool(data.get("remember_me", False))

        errors: dict[str, str] = {}
        if not identifier:
            errors["identifier"] = "Vui lòng nhập Email hoặc tên người dùng."
        if not password:
            errors["password"] = "Vui lòng nhập mật khẩu."
        if errors:
            raise ValidationError(next(iter(errors.values())), errors)

        return cls(identifier=identifier, password=password, remember_me=remember_me)


@dataclass(slots=True)
class ChangePasswordInputModel:
    current_password: str
    new_password: str
    confirm_password: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ChangePasswordInputModel":
        cur = str(data.get("current_password") or "")
        new = str(data.get("new_password") or "")
        confirm = str(data.get("confirm_password") or "")

        errors: dict[str, str] = {}
        if not cur:
            errors["current_password"] = "Vui lòng nhập mật khẩu hiện tại."
        if len(new) < 6 or len(new) > 100:
            errors["new_password"] = "Mật khẩu mới phải từ 6 đến 100 ký tự."
        if confirm != new:
            errors["confirm_password"] = "Xác nhận mật khẩu mới không khớp."
        if errors:
            raise ValidationError(next(iter(errors.values())), errors)

        return cls(current_password=cur, new_password=new, confirm_password=confirm)


@dataclass(slots=True)
class ForgotResetInputModel:
    email: str
    otp_code: str
    new_password: str
    confirm_password: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ForgotResetInputModel":
        email = str(data.get("email") or "").strip().lower()
        otp_code = "".join(str(data.get("otp_code") or "").split())
        new_pw = str(data.get("new_password") or "")
        confirm = str(data.get("confirm_password") or "")

        errors: dict[str, str] = {}
        if not email or len(email) > 120 or not _EMAIL_RE.match(email):
            errors["email"] = "Vui lòng nhập địa chỉ email hợp lệ."
        if not _OTP_CODE_RE.match(otp_code):
            errors["otp_code"] = "Mã xác minh OTP phải gồm đúng 6 chữ số."
        if len(new_pw) < 6 or len(new_pw) > 100:
            errors["new_password"] = "Mật khẩu mới phải từ 6 đến 100 ký tự."
        if confirm != new_pw:
            errors["confirm_password"] = "Xác nhận mật khẩu mới không khớp."
        if errors:
            raise ValidationError(next(iter(errors.values())), errors)

        return cls(
            email=email,
            otp_code=otp_code,
            new_password=new_pw,
            confirm_password=confirm,
        )


# ---------------------------------------------------------------------------
# 3. Password Hashing & Signed Session Cookie Engine
# ---------------------------------------------------------------------------


def hash_password(password: str) -> str:
    """Hash password with scrypt + 16-byte random salt."""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=16384,
        r=8,
        p=1,
        dklen=32,
    )
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify plaintext password against stored scrypt hash in constant time."""
    try:
        scheme, salt_hex, digest_hex = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=16384,
            r=8,
            p=1,
            dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(val: str) -> bytes:
    pad = "=" * ((4 - len(val) % 4) % 4)
    return base64.urlsafe_b64decode(val + pad)


class SessionTokenManager:
    """Sign and verify HttpOnly session cookies with sliding expiration."""

    def __init__(self, secret_path: Path) -> None:
        self._secret_path = secret_path
        self._secret: bytes | None = None
        self._lock = threading.Lock()

    def _get_secret(self) -> bytes:
        env_secret = os.environ.get("OFFICEFLOW_SESSION_SECRET", "").strip()
        if env_secret:
            return env_secret.encode("utf-8")
        with self._lock:
            if self._secret is not None:
                return self._secret
            self._secret_path.parent.mkdir(parents=True, exist_ok=True)
            if self._secret_path.is_file():
                raw = self._secret_path.read_text(encoding="utf-8").strip()
                if len(raw) >= 32:
                    self._secret = raw.encode("utf-8")
                    return self._secret
            generated = secrets.token_hex(32)
            try:
                if os.name != "nt":
                    try:
                        fd = os.open(
                            str(self._secret_path),
                            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                            0o600,
                        )
                    except FileExistsError:
                        existing = self._secret_path.read_text(encoding="utf-8").strip()
                        if len(existing) >= 32:
                            os.chmod(self._secret_path, 0o600)
                            self._secret = existing.encode("utf-8")
                            return self._secret
                        fd = os.open(
                            str(self._secret_path),
                            os.O_CREAT | os.O_TRUNC | os.O_WRONLY,
                            0o600,
                        )
                    with os.fdopen(fd, "w", encoding="utf-8") as fh:
                        fh.write(generated)
                    os.chmod(self._secret_path, 0o600)
                else:
                    self._secret_path.write_text(generated, encoding="utf-8")
            except OSError:
                pass
            self._secret = generated.encode("utf-8")
            return self._secret

    def create_token(
        self,
        user_id: int,
        role: str,
        *,
        remember_me: bool = False,
        token_version: int = 1,
    ) -> tuple[str, int]:
        now = int(time.time())
        ttl = SESSION_TTL_REMEMBER if remember_me else SESSION_TTL_DEFAULT
        payload = {
            "uid": int(user_id),
            "role": role,
            "tv": int(token_version or 1),
            "rem": bool(remember_me),
            "iat": now,
            "exp": now + ttl,
        }
        body = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        sig = _b64url_encode(
            hmac.new(self._get_secret(), body.encode("ascii"), hashlib.sha256).digest()
        )
        return f"{body}.{sig}", ttl

    def _derive_key(self, purpose: bytes) -> bytes:
        return hmac.new(self._get_secret(), purpose, hashlib.sha256).digest()

    def encrypt_secret(self, plaintext: str) -> str:
        """Authenticated symmetric encryption (HMAC-SHA256 CTR + MAC) with zero external deps."""
        raw = (plaintext or "").encode("utf-8")
        if not raw:
            return ""
        nonce = secrets.token_bytes(16)
        enc_key = self._derive_key(b"autosuite-enc-v1")
        mac_key = self._derive_key(b"autosuite-mac-v1")
        keystream = bytearray()
        counter = 0
        while len(keystream) < len(raw):
            block = hmac.new(
                enc_key, nonce + counter.to_bytes(4, "big"), hashlib.sha256
            ).digest()
            keystream.extend(block)
            counter += 1
        ct = bytes(a ^ b for a, b in zip(raw, keystream[: len(raw)]))
        mac = hmac.new(mac_key, b"enc1|" + nonce + ct, hashlib.sha256).hexdigest()
        return f"enc1${nonce.hex()}${ct.hex()}${mac}"

    def decrypt_secret(self, stored: str) -> str:
        """Decrypt an `enc1$...` value; passes legacy plaintext through safely."""
        val = (stored or "").strip()
        if not val:
            return ""
        if not val.startswith("enc1$"):
            return val
        parts = val.split("$")
        if len(parts) != 4:
            return ""
        _, nonce_hex, ct_hex, mac_hex = parts
        try:
            nonce = bytes.fromhex(nonce_hex)
            ct = bytes.fromhex(ct_hex)
        except ValueError:
            return ""
        mac_key = self._derive_key(b"autosuite-mac-v1")
        expected_mac = hmac.new(mac_key, b"enc1|" + nonce + ct, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(mac_hex, expected_mac):
            return ""
        enc_key = self._derive_key(b"autosuite-enc-v1")
        keystream = bytearray()
        counter = 0
        while len(keystream) < len(ct):
            block = hmac.new(
                enc_key, nonce + counter.to_bytes(4, "big"), hashlib.sha256
            ).digest()
            keystream.extend(block)
            counter += 1
        pt = bytes(a ^ b for a, b in zip(ct, keystream[: len(ct)]))
        try:
            return pt.decode("utf-8")
        except UnicodeDecodeError:
            return ""

    def verify_token(self, token: str) -> tuple[dict[str, Any] | None, bool]:
        """Return (payload, needs_sliding_refresh) if valid, else (None, False)."""
        if not token or "." not in token:
            return None, False
        parts = token.split(".", 1)
        if len(parts) != 2:
            return None, False
        body, sig = parts
        expected_sig = _b64url_encode(
            hmac.new(self._get_secret(), body.encode("ascii"), hashlib.sha256).digest()
        )
        if not hmac.compare_digest(sig, expected_sig):
            return None, False
        try:
            payload = json.loads(_b64url_decode(body).decode("utf-8"))
        except Exception:
            return None, False
        if not isinstance(payload, dict):
            return None, False
        now = int(time.time())
        exp = int(payload.get("exp") or 0)
        iat = int(payload.get("iat") or 0)
        if exp <= now or not payload.get("uid"):
            return None, False
        total_ttl = max(exp - iat, 60)
        elapsed = now - iat
        needs_refresh = elapsed >= (total_ttl * 0.25)
        return payload, needs_refresh


# ---------------------------------------------------------------------------
# 4. SQLite Repository & Auth Service
# ---------------------------------------------------------------------------


class AuthRepository:
    """Lightweight SQLite data access layer for Users and Conversion History."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = db_path
        self._init_lock = threading.Lock()
        self._initialized_path: Path | None = None

    @property
    def db_path(self) -> Path:
        return self._db_path if self._db_path is not None else resolve_db_path()

    @contextmanager
    def _connect(self):
        path = self.db_path
        self._ensure_schema(path)
        conn = sqlite3.connect(str(path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
        finally:
            conn.close()

    def _ensure_schema(self, path: Path) -> None:
        if self._initialized_path == path and path.is_file():
            return
        with self._init_lock:
            if self._initialized_path == path and path.is_file():
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(path), timeout=10.0)
            try:
                conn.execute("PRAGMA journal_mode = WAL")
                conn.execute("PRAGMA foreign_keys = ON")
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS users (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        username TEXT NOT NULL,
                        username_lower TEXT NOT NULL UNIQUE,
                        email TEXT NOT NULL UNIQUE,
                        password_hash TEXT NOT NULL,
                        role TEXT NOT NULL DEFAULT 'User',
                        is_disabled INTEGER NOT NULL DEFAULT 0,
                        email_verified INTEGER NOT NULL DEFAULT 0,
                        token_version INTEGER NOT NULL DEFAULT 1,
                        created_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS admin_audit_logs (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        actor_id INTEGER,
                        actor_username TEXT NOT NULL,
                        action TEXT NOT NULL,
                        target TEXT NOT NULL DEFAULT '',
                        detail TEXT NOT NULL DEFAULT '',
                        created_at TEXT NOT NULL
                    );

                    CREATE INDEX IF NOT EXISTS idx_audit_created
                    ON admin_audit_logs(id DESC);

                    CREATE TABLE IF NOT EXISTS app_settings (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS email_otps (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        email TEXT NOT NULL,
                        purpose TEXT NOT NULL,
                        code_hash TEXT NOT NULL,
                        expires_at INTEGER NOT NULL,
                        attempts INTEGER NOT NULL DEFAULT 0,
                        consumed INTEGER NOT NULL DEFAULT 0,
                        created_at INTEGER NOT NULL
                    );

                    CREATE INDEX IF NOT EXISTS idx_otp_email_purpose
                    ON email_otps(email, purpose, id DESC);

                    CREATE TABLE IF NOT EXISTS conversion_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL,
                        job_id TEXT NOT NULL,
                        target_format TEXT NOT NULL,
                        file_count INTEGER NOT NULL DEFAULT 1,
                        summary_names TEXT NOT NULL,
                        total_bytes INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL,
                        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                    );

                    CREATE INDEX IF NOT EXISTS idx_history_user_created
                    ON conversion_history(user_id, id DESC);
                    """
                )
                cols = {
                    row[1]
                    for row in conn.execute("PRAGMA table_info(users)").fetchall()
                }
                if "is_disabled" not in cols:
                    conn.execute(
                        "ALTER TABLE users ADD COLUMN is_disabled INTEGER NOT NULL DEFAULT 0"
                    )
                if "email_verified" not in cols:
                    conn.execute(
                        "ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0"
                    )
                if "token_version" not in cols:
                    conn.execute(
                        "ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 1"
                    )
                conn.commit()
            finally:
                conn.close()
            self._initialized_path = path

    @staticmethod
    def _row_to_user(row: sqlite3.Row | None) -> UserEntity | None:
        if row is None:
            return None
        keys = set(row.keys())
        return UserEntity(
            id=int(row["id"]),
            username=str(row["username"]),
            email=str(row["email"]),
            password_hash=str(row["password_hash"]),
            role=str(row["role"]),
            created_at=str(row["created_at"]),
            is_disabled=bool(row["is_disabled"]) if "is_disabled" in keys else False,
            email_verified=bool(row["email_verified"]) if "email_verified" in keys else False,
            token_version=int(row["token_version"]) if "token_version" in keys and row["token_version"] else 1,
        )

    def count_users(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()
            return int(row["cnt"]) if row else 0

    def count_admins(self, *, active_only: bool = False) -> int:
        sql = (
            "SELECT COUNT(*) AS cnt FROM users WHERE role = 'Admin' AND is_disabled = 0"
            if active_only
            else "SELECT COUNT(*) AS cnt FROM users WHERE role = 'Admin'"
        )
        with self._connect() as conn:
            row = conn.execute(sql).fetchone()
            return int(row["cnt"]) if row else 0

    def set_user_disabled(self, user_id: int, disabled: bool) -> UserEntity | None:
        with self._connect() as conn:
            if disabled:
                conn.execute(
                    "UPDATE users SET is_disabled = 1, token_version = token_version + 1 WHERE id = ?",
                    (int(user_id),),
                )
            else:
                conn.execute(
                    "UPDATE users SET is_disabled = 0 WHERE id = ?",
                    (int(user_id),),
                )
            conn.commit()
            row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
            return self._row_to_user(row)

    def add_audit_log(
        self,
        actor_id: int | None,
        actor_username: str,
        action: str,
        target: str = "",
        detail: str = "",
    ) -> None:
        created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO admin_audit_logs (actor_id, actor_username, action, target, detail, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    int(actor_id) if actor_id is not None else None,
                    (actor_username or "system")[:60],
                    (action or "")[:60],
                    (target or "")[:120],
                    (detail or "")[:240],
                    created_at,
                ),
            )
            conn.execute(
                "DELETE FROM admin_audit_logs WHERE id NOT IN (SELECT id FROM admin_audit_logs ORDER BY id DESC LIMIT 200)"
            )
            conn.commit()

    def list_audit_logs(self, limit: int = 40) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, actor_id, actor_username, action, target, detail, created_at "
                "FROM admin_audit_logs ORDER BY id DESC LIMIT ?",
                (max(1, min(100, int(limit))),),
            ).fetchall()
            return [dict(r) for r in rows]

    def backup_to_file(self, dst_path: Path) -> Path:
        """Create a consistent online SQLite snapshot safe under WAL concurrency."""
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as src_conn:
            dst_conn = sqlite3.connect(str(dst_path), timeout=10.0)
            try:
                src_conn.backup(dst_conn, pages=100)
            except BaseException:
                dst_conn.close()
                try:
                    dst_path.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
            else:
                dst_conn.close()
        return dst_path

    def prune_expired_otps(self, now: int | None = None) -> int:
        ts = int(now if now is not None else time.time())
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM email_otps WHERE expires_at < ? OR (consumed = 1 AND created_at < ?)",
                (ts - 3600, ts - 86400),
            )
            conn.commit()
            return int(cur.rowcount or 0)

    def get_setting(self, key: str, default: str = "") -> str:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM app_settings WHERE key = ?", (key,)
            ).fetchone()
            return str(row["value"]) if row is not None else default

    def set_setting(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO app_settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value)),
            )
            conn.commit()

    def get_dashboard_stats(self) -> dict[str, int]:
        with self._connect() as conn:
            u_row = conn.execute(
                "SELECT COUNT(*) AS total, "
                "SUM(CASE WHEN role = 'Admin' THEN 1 ELSE 0 END) AS admins, "
                "SUM(CASE WHEN is_disabled = 1 THEN 1 ELSE 0 END) AS disabled "
                "FROM users"
            ).fetchone()
            h_row = conn.execute(
                "SELECT COUNT(*) AS jobs, "
                "COALESCE(SUM(file_count), 0) AS files, "
                "COALESCE(SUM(total_bytes), 0) AS bytes "
                "FROM conversion_history"
            ).fetchone()
        return {
            "total_users": int((u_row["total"] if u_row else 0) or 0),
            "admin_users": int((u_row["admins"] if u_row else 0) or 0),
            "disabled_users": int((u_row["disabled"] if u_row else 0) or 0),
            "total_history_jobs": int((h_row["jobs"] if h_row else 0) or 0),
            "total_history_files": int((h_row["files"] if h_row else 0) or 0),
            "total_history_bytes": int((h_row["bytes"] if h_row else 0) or 0),
        }

    def get_user_by_id(self, user_id: int) -> UserEntity | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
            return self._row_to_user(row)

    def get_user_by_identifier(self, identifier: str) -> UserEntity | None:
        key = identifier.strip().lower()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE email = ? OR username_lower = ?",
                (key, key),
            ).fetchone()
            return self._row_to_user(row)

    def create_user(
        self,
        username: str,
        email: str,
        password_hash: str,
        role: str,
        *,
        email_verified: bool = False,
    ) -> UserEntity:
        created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO users (username, username_lower, email, password_hash, role, email_verified, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    username,
                    username.lower(),
                    email.lower(),
                    password_hash,
                    role,
                    1 if email_verified else 0,
                    created_at,
                ),
            )
            conn.commit()
            uid = int(cur.lastrowid)
        return UserEntity(
            id=uid,
            username=username,
            email=email.lower(),
            password_hash=password_hash,
            role=role,
            created_at=created_at,
            email_verified=bool(email_verified),
        )

    def get_latest_otp(self, email: str, purpose: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM email_otps
                WHERE email = ? AND purpose = ?
                ORDER BY id DESC LIMIT 1
                """,
                (email.strip().lower(), purpose),
            ).fetchone()
            return dict(row) if row is not None else None

    def create_otp(
        self,
        email: str,
        purpose: str,
        code_hash: str,
        expires_at: int,
        created_at: int,
    ) -> int:
        key = email.strip().lower()
        with self._connect() as conn:
            conn.execute(
                "UPDATE email_otps SET consumed = 1 WHERE email = ? AND purpose = ? AND consumed = 0",
                (key, purpose),
            )
            # Prune expired rows older than 24h to keep DB small
            conn.execute("DELETE FROM email_otps WHERE expires_at < ?", (created_at - 86400,))
            cur = conn.execute(
                """
                INSERT INTO email_otps (email, purpose, code_hash, expires_at, attempts, consumed, created_at)
                VALUES (?, ?, ?, ?, 0, 0, ?)
                """,
                (key, purpose, code_hash, int(expires_at), int(created_at)),
            )
            conn.commit()
            return int(cur.lastrowid)

    def delete_otp(self, otp_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM email_otps WHERE id = ?", (int(otp_id),))
            conn.commit()

    def increment_otp_attempts(self, otp_id: int) -> int:
        with self._connect() as conn:
            conn.execute(
                "UPDATE email_otps SET attempts = attempts + 1 WHERE id = ?",
                (int(otp_id),),
            )
            row = conn.execute(
                "SELECT attempts FROM email_otps WHERE id = ?", (int(otp_id),)
            ).fetchone()
            conn.commit()
            return int(row["attempts"]) if row else 0

    def consume_otp(self, otp_id: int) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE email_otps SET consumed = 1 WHERE id = ?", (int(otp_id),))
            conn.commit()

    def verify_and_consume_otp_atomic(
        self,
        email: str,
        purpose: str,
        actual_hash: str,
        *,
        now: int,
        max_attempts: int,
    ) -> tuple[str, int]:
        """Atomically verify & consume an OTP under BEGIN IMMEDIATE to prevent concurrent races."""
        key = email.strip().lower()
        with self._connect() as conn:
            conn.isolation_level = None
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    """
                    SELECT id, code_hash, expires_at, attempts, consumed
                    FROM email_otps
                    WHERE email = ? AND purpose = ?
                    ORDER BY id DESC LIMIT 1
                    """,
                    (key, purpose),
                ).fetchone()
                if row is None or int(row["consumed"]):
                    conn.execute("COMMIT")
                    return "missing", 0
                otp_id = int(row["id"])
                if int(row["expires_at"]) < now:
                    conn.execute("UPDATE email_otps SET consumed = 1 WHERE id = ?", (otp_id,))
                    conn.execute("COMMIT")
                    return "expired", 0
                if int(row["attempts"]) >= max_attempts:
                    conn.execute("UPDATE email_otps SET consumed = 1 WHERE id = ?", (otp_id,))
                    conn.execute("COMMIT")
                    return "locked", 0
                if not hmac.compare_digest(actual_hash, str(row["code_hash"])):
                    new_attempts = int(row["attempts"]) + 1
                    if new_attempts >= max_attempts:
                        conn.execute(
                            "UPDATE email_otps SET attempts = ?, consumed = 1 WHERE id = ?",
                            (new_attempts, otp_id),
                        )
                        conn.execute("COMMIT")
                        return "mismatch_locked", 0
                    conn.execute(
                        "UPDATE email_otps SET attempts = ? WHERE id = ?",
                        (new_attempts, otp_id),
                    )
                    conn.execute("COMMIT")
                    return "mismatch", max(0, max_attempts - new_attempts)
                conn.execute("UPDATE email_otps SET consumed = 1 WHERE id = ?", (otp_id,))
                conn.execute("COMMIT")
                return "ok", 0
            except BaseException:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise

    def update_user_role_atomic(self, user_id: int, new_role: str) -> tuple[str, UserEntity | None]:
        with self._connect() as conn:
            conn.isolation_level = None
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
                if row is None:
                    conn.execute("COMMIT")
                    return "not_found", None
                if str(row["role"]) == "Admin" and new_role != "Admin":
                    cnt = conn.execute(
                        "SELECT COUNT(*) AS cnt FROM users WHERE role = 'Admin'"
                    ).fetchone()
                    if int(cnt["cnt"] if cnt else 0) <= 1:
                        conn.execute("COMMIT")
                        return "last_admin", None
                conn.execute("UPDATE users SET role = ? WHERE id = ?", (new_role, int(user_id)))
                updated = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
                conn.execute("COMMIT")
                return "ok", self._row_to_user(updated)
            except BaseException:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise

    def set_user_disabled_atomic(self, user_id: int, disabled: bool) -> tuple[str, UserEntity | None]:
        with self._connect() as conn:
            conn.isolation_level = None
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
                if row is None:
                    conn.execute("COMMIT")
                    return "not_found", None
                if str(row["role"]) == "Admin" and disabled:
                    cnt = conn.execute(
                        "SELECT COUNT(*) AS cnt FROM users WHERE role = 'Admin' AND is_disabled = 0"
                    ).fetchone()
                    if int(cnt["cnt"] if cnt else 0) <= 1:
                        conn.execute("COMMIT")
                        return "last_admin", None
                if disabled:
                    conn.execute(
                        "UPDATE users SET is_disabled = 1, token_version = token_version + 1 WHERE id = ?",
                        (int(user_id),),
                    )
                else:
                    conn.execute(
                        "UPDATE users SET is_disabled = 0 WHERE id = ?",
                        (int(user_id),),
                    )
                updated = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
                conn.execute("COMMIT")
                return "ok", self._row_to_user(updated)
            except BaseException:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise

    def delete_user_atomic(self, user_id: int) -> str:
        with self._connect() as conn:
            conn.isolation_level = None
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
                if row is None:
                    conn.execute("COMMIT")
                    return "not_found"
                if str(row["role"]) == "Admin":
                    cnt = conn.execute(
                        "SELECT COUNT(*) AS cnt FROM users WHERE role = 'Admin'"
                    ).fetchone()
                    if int(cnt["cnt"] if cnt else 0) <= 1:
                        conn.execute("COMMIT")
                        return "last_admin"
                cur = conn.execute("DELETE FROM users WHERE id = ?", (int(user_id),))
                conn.execute("COMMIT")
                return "ok" if cur.rowcount > 0 else "not_found"
            except BaseException:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise

    def update_password_hash(self, user_id: int, new_hash: str) -> int:
        with self._connect() as conn:
            conn.execute(
                "UPDATE users SET password_hash = ?, token_version = token_version + 1 WHERE id = ?",
                (new_hash, int(user_id)),
            )
            row = conn.execute(
                "SELECT token_version FROM users WHERE id = ?", (int(user_id),)
            ).fetchone()
            conn.commit()
            return int(row["token_version"]) if row else 1

    def list_users(self) -> list[UserEntity]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM users ORDER BY id ASC").fetchall()
            return [u for row in rows if (u := self._row_to_user(row)) is not None]

    def update_user_role(self, user_id: int, role: str) -> UserEntity | None:
        with self._connect() as conn:
            conn.execute("UPDATE users SET role = ? WHERE id = ?", (role, int(user_id)))
            conn.commit()
            row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
            return self._row_to_user(row)

    def delete_user(self, user_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM users WHERE id = ?", (int(user_id),))
            conn.commit()
            return cur.rowcount > 0

    def add_history(
        self,
        user_id: int,
        job_id: str,
        target_format: str,
        file_count: int,
        summary_names: str,
        total_bytes: int,
    ) -> ConversionHistoryEntity:
        created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO conversion_history
                    (user_id, job_id, target_format, file_count, summary_names, total_bytes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(user_id),
                    job_id,
                    target_format,
                    int(file_count),
                    summary_names[:300],
                    int(total_bytes),
                    created_at,
                ),
            )
            # Keep latest 100 history rows per user so SQLite stays tiny
            conn.execute(
                """
                DELETE FROM conversion_history
                WHERE user_id = ? AND id NOT IN (
                    SELECT id FROM conversion_history
                    WHERE user_id = ? ORDER BY id DESC LIMIT 100
                )
                """,
                (int(user_id), int(user_id)),
            )
            conn.commit()
            hid = int(cur.lastrowid)
        return ConversionHistoryEntity(
            id=hid,
            user_id=int(user_id),
            job_id=job_id,
            target_format=target_format,
            file_count=int(file_count),
            summary_names=summary_names[:300],
            total_bytes=int(total_bytes),
            created_at=created_at,
        )

    def list_history(self, user_id: int, limit: int = 50) -> list[ConversionHistoryEntity]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM conversion_history
                WHERE user_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (int(user_id), int(limit)),
            ).fetchall()
            return [
                ConversionHistoryEntity(
                    id=int(r["id"]),
                    user_id=int(r["user_id"]),
                    job_id=str(r["job_id"]),
                    target_format=str(r["target_format"]),
                    file_count=int(r["file_count"]),
                    summary_names=str(r["summary_names"]),
                    total_bytes=int(r["total_bytes"]),
                    created_at=str(r["created_at"]),
                )
                for r in rows
            ]

    def delete_history_item(self, user_id: int, history_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM conversion_history WHERE id = ? AND user_id = ?",
                (int(history_id), int(user_id)),
            )
            conn.commit()
            return cur.rowcount > 0

    def clear_user_history(self, user_id: int) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM conversion_history WHERE user_id = ?",
                (int(user_id),),
            )
            conn.commit()
            return int(cur.rowcount or 0)


class AuthService:
    """Application Service orchestrating registration, login, RBAC, and rate limiting."""

    def __init__(self, repo: AuthRepository | None = None) -> None:
        self.repo = repo or AuthRepository()
        self._tokens: SessionTokenManager | None = None
        self._failed_attempts: dict[str, list[float]] = {}
        self._rate_lock = threading.Lock()

    @property
    def tokens(self) -> SessionTokenManager:
        secret_file = self.repo.db_path.with_name(".session_secret")
        if self._tokens is None or self._tokens._secret_path != secret_file:
            self._tokens = SessionTokenManager(secret_file)
        return self._tokens

    def _check_rate_limit(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - 300.0
        with self._rate_lock:
            existing = self._failed_attempts.get(key)
            if not existing:
                return
            attempts = [t for t in existing if t > cutoff]
            if attempts:
                self._failed_attempts[key] = attempts
            else:
                self._failed_attempts.pop(key, None)
            if len(attempts) >= 10:
                raise ValidationError(
                    "Bạn đã thử đăng nhập sai quá nhiều lần. Vui lòng thử lại sau 5 phút."
                )

    def _record_failure(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - 300.0
        with self._rate_lock:
            self._failed_attempts.setdefault(key, []).append(now)
            if len(self._failed_attempts) > 1024:
                stale = [k for k, ts in self._failed_attempts.items() if not any(t > cutoff for t in ts)]
                for k in stale:
                    self._failed_attempts.pop(k, None)
                while len(self._failed_attempts) > 1024:
                    oldest_key = next(iter(self._failed_attempts))
                    self._failed_attempts.pop(oldest_key, None)

    def _clear_failures(self, key: str) -> None:
        with self._rate_lock:
            self._failed_attempts.pop(key, None)

    def ensure_default_admin(
        self,
        username: str | None = None,
        email: str | None = None,
        password: str | None = None,
    ) -> UserViewModel | None:
        """Seed a default Admin account if the database currently has no Admin."""
        if os.environ.get("OFFICEFLOW_REQUIRE_AUTH", "").strip().lower() in {"1", "true", "yes"}:
            if self.repo.get_setting("require_auth", "") == "":
                self.repo.set_setting("require_auth", "1")
        if os.environ.get("OFFICEFLOW_REQUIRE_EMAIL_OTP", "").strip().lower() in {"1", "true", "yes"}:
            if self.repo.get_setting("require_email_otp", "") == "":
                self.repo.set_setting("require_email_otp", "1")
        if os.environ.get("OFFICEFLOW_SEED_ADMIN", "1").strip().lower() in {"0", "false", "no"}:
            return None
        if self.repo.count_admins() > 0:
            return None

        admin_user = (username or os.environ.get("OFFICEFLOW_ADMIN_USERNAME") or "admin").strip()
        admin_email = (
            email or os.environ.get("OFFICEFLOW_ADMIN_EMAIL") or "admin@autosuite.local"
        ).strip().lower()
        admin_pw = password or os.environ.get("OFFICEFLOW_ADMIN_PASSWORD") or "Admin@123"

        existing = self.repo.get_user_by_identifier(admin_email) or self.repo.get_user_by_identifier(
            admin_user
        )
        if existing is not None:
            promoted = self.repo.update_user_role(existing.id, "Admin")
            return UserViewModel.from_entity(promoted) if promoted else None

        try:
            created = self.repo.create_user(admin_user, admin_email, hash_password(admin_pw), "Admin")
            return UserViewModel.from_entity(created)
        except sqlite3.IntegrityError:
            return None

    def _hash_otp(self, email: str, purpose: str, code: str) -> str:
        msg = f"{email.strip().lower()}:{purpose}:{code}".encode("utf-8")
        return hmac.new(self.tokens._get_secret(), msg, hashlib.sha256).hexdigest()

    def get_smtp_config(self):
        from .mailer import resolve_smtp_config

        return resolve_smtp_config(self.repo, decryptor=self.tokens.decrypt_secret)

    def update_smtp_config(
        self,
        *,
        host: str | None = None,
        port: int | None = None,
        username: str | None = None,
        password: str | None = None,
        from_name: str | None = None,
        require_email_otp: bool | None = None,
    ) -> dict[str, Any]:
        if host is not None:
            import ipaddress

            clean_host = re.sub(r"[\r\n\x00]", "", host).strip().rstrip(".")[:120] or "smtp.gmail.com"
            low_host = clean_host.lower()
            if (
                any(ch.isspace() for ch in clean_host)
                or "/" in clean_host
                or "@" in clean_host
                or low_host in {"localhost", "127.0.0.1", "::1"}
                or low_host.endswith(".local")
                or low_host.endswith(".internal")
            ):
                raise ValidationError("Máy chủ SMTP không hợp lệ hoặc thuộc địa chỉ mạng nội bộ.")
            try:
                ip_obj = ipaddress.ip_address(low_host.strip("[]"))
            except ValueError:
                ip_obj = None
            if ip_obj is not None:
                ip_check = getattr(ip_obj, "ipv4_mapped", None) or ip_obj
                if not ip_check.is_global:
                    raise ValidationError("Máy chủ SMTP không được trỏ vào địa chỉ IP nội bộ.")
            self.repo.set_setting("smtp_host", clean_host)
        if port is not None:
            try:
                p = int(port)
            except (TypeError, ValueError) as exc:
                raise ValidationError("Cổng SMTP không hợp lệ (thường là 587 hoặc 465).") from exc
            if p < 1 or p > 65535:
                raise ValidationError("Cổng SMTP phải nằm trong khoảng 1–65535.")
            self.repo.set_setting("smtp_port", str(p))
        if username is not None:
            u = re.sub(r"[\r\n\x00]", "", username).strip().lower()
            if u and not _EMAIL_RE.match(u):
                raise ValidationError("Địa chỉ Gmail gửi OTP không hợp lệ.")
            self.repo.set_setting("smtp_user", u)
        if password is not None:
            raw_pw = re.sub(r"[\r\n\x00]", "", password).strip()
            if raw_pw == "__CLEAR__":
                self.repo.set_setting("smtp_pass", "")
            elif raw_pw:
                self.repo.set_setting("smtp_pass", self.tokens.encrypt_secret(raw_pw))
        if from_name is not None:
            safe_from = re.sub(r"[\r\n\x00]", " ", from_name).strip()[:60] or "AutoSuite"
            self.repo.set_setting("smtp_from_name", safe_from)

        cfg = self.get_smtp_config()
        if require_email_otp is not None:
            self.repo.set_setting("require_email_otp", "1" if require_email_otp else "0")
        elif cfg.configured and self.repo.get_setting("require_email_otp", "") == "":
            # Automatically turn on Gmail OTP verification once Admin saves SMTP for the first time
            self.repo.set_setting("require_email_otp", "1")

        return {
            **cfg.to_safe_dict(),
            "require_email_otp": self.get_security_settings()["require_email_otp"],
            "email_otp_required": self.get_security_settings()["email_otp_required"],
        }

    def get_ai_runtime_credentials(self) -> dict[str, str]:
        """Return decrypted Cloud AI settings (DB override -> env fallback) for internal backend use."""
        raw_enc = self.repo.get_setting("ai_api_key", "").strip()
        db_key = ""
        if raw_enc:
            try:
                db_key = self.tokens.decrypt_secret(raw_enc).strip()
            except Exception:
                db_key = ""
        env_key = os.environ.get("OPENAI_API_KEY", "").strip()
        api_key = db_key or env_key

        db_base = self.repo.get_setting("ai_base_url", "").strip()
        env_base = (
            os.environ.get("OFFICEFLOW_OPENAI_BASE_URL", "").strip()
            or os.environ.get("OPENAI_BASE_URL", "").strip()
        )
        base_url = db_base or env_base or "https://api.openai.com/v1"

        db_model = self.repo.get_setting("ai_model", "").strip()
        env_model = os.environ.get("OFFICEFLOW_OPENAI_MODEL", "").strip()
        model = db_model or env_model or "gpt-4o-mini"

        source = "admin_db" if db_key else ("env" if env_key else "none")
        return {
            "api_key": api_key,
            "base_url": base_url,
            "model": model,
            "source": source,
            "has_db_key": "1" if db_key else "0",
        }

    def get_ai_config_safe(self) -> dict[str, Any]:
        """Return safe non-secret summary of Cloud AI config for Admin UI."""
        creds = self.get_ai_runtime_credentials()
        key = creds["api_key"]
        masked = ""
        if key:
            masked = f"{key[:4]}…{key[-4:]}" if len(key) > 10 else "••••••••"
        return {
            "configured": bool(key),
            "base_url": creds["base_url"],
            "model": creds["model"],
            "api_key_masked": masked,
            "source": creds["source"],
        }

    def update_ai_config(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
    ) -> dict[str, Any]:
        """Save encrypted Cloud AI key + validated HTTPS base URL + model name."""
        import ipaddress
        import socket
        from urllib.parse import urlparse

        new_base_url: str | None = None
        if base_url is not None:
            clean_url = re.sub(r"[\r\n\x00]", "", base_url).strip()[:240]
            if clean_url:
                parsed = urlparse(clean_url)
                host = (parsed.hostname or "").strip().lower().rstrip(".")
                if parsed.scheme != "https" or not host:
                    raise ValidationError("Base URL của Cloud AI phải dùng giao thức https:// hợp lệ.")
                if parsed.username or parsed.password or "@" in (parsed.netloc or "") or parsed.query or parsed.fragment:
                    raise ValidationError("Base URL Cloud AI không được chứa thông tin đăng nhập hoặc tham số query.")
                if (
                    host in {"localhost", "127.0.0.1", "::1"}
                    or host.endswith(".local")
                    or host.endswith(".internal")
                ):
                    raise ValidationError("Base URL Cloud AI không được trỏ vào địa chỉ nội bộ.")
                try:
                    ip_obj = ipaddress.ip_address(host)
                except ValueError:
                    ip_obj = None
                if ip_obj is not None:
                    ip_check = getattr(ip_obj, "ipv4_mapped", None) or ip_obj
                    if not ip_check.is_global:
                        raise ValidationError("Base URL Cloud AI không được trỏ vào IP nội bộ.")
                else:
                    try:
                        infos = socket.getaddrinfo(
                            host, parsed.port or 443, type=socket.SOCK_STREAM
                        )
                    except socket.gaierror:
                        infos = []
                    for _fam, _t, _p, _cn, sockaddr in infos:
                        try:
                            resolved_ip = ipaddress.ip_address(sockaddr[0])
                        except ValueError:
                            continue
                        ip_check = getattr(resolved_ip, "ipv4_mapped", None) or resolved_ip
                        if not ip_check.is_global:
                            raise ValidationError(
                                "Base URL Cloud AI phân giải sang địa chỉ IP nội bộ và đã bị chặn."
                            )
                new_base_url = clean_url.rstrip("/")
            else:
                new_base_url = ""

            # Prevent exfiltrating an existing stored API key to a newly swapped host
            existing_db_key = self.repo.get_setting("ai_api_key", "").strip()
            existing_base = (
                self.repo.get_setting("ai_base_url", "").strip().rstrip("/")
                or "https://api.openai.com/v1"
            )
            effective_new_base = new_base_url or "https://api.openai.com/v1"
            existing_host = (urlparse(existing_base).hostname or "").strip().lower().rstrip(".")
            new_host = (urlparse(effective_new_base).hostname or "").strip().lower().rstrip(".")
            incoming_key = (api_key or "").strip()
            if existing_db_key and new_host and new_host != existing_host and not incoming_key:
                raise ValidationError(
                    "Khi đổi Base URL sang máy chủ AI khác, vui lòng nhập lại API Key mới tương ứng."
                )

        if api_key is not None:
            raw_key = api_key.strip()
            if raw_key and raw_key != "__CLEAR__":
                if len(raw_key) < 8 or len(raw_key) > 300:
                    raise ValidationError("API Key không hợp lệ (cần từ 8 đến 300 ký tự).")

        if new_base_url is not None:
            self.repo.set_setting("ai_base_url", new_base_url)

        if model is not None:
            clean_model = re.sub(r"[\r\n\x00]", "", model).strip()[:100]
            self.repo.set_setting("ai_model", clean_model)

        if api_key is not None:
            raw_key = api_key.strip()
            if raw_key == "__CLEAR__":
                self.repo.set_setting("ai_api_key", "")
            elif raw_key:
                self.repo.set_setting("ai_api_key", self.tokens.encrypt_secret(raw_key))

        return self.get_ai_config_safe()

    def request_email_otp(
        self,
        email: str,
        purpose: str,
        *,
        sender: Any | None = None,
    ) -> dict[str, Any]:
        from .mailer import send_otp_email

        clean_email = (email or "").strip().lower()
        clean_purpose = (purpose or "").strip().lower()
        if clean_purpose not in VALID_OTP_PURPOSES:
            raise ValidationError("Mục đích gửi mã OTP không hợp lệ.")
        if clean_purpose == "register":
            email_err = validate_registration_email(clean_email)
            if email_err:
                raise ValidationError(email_err, {"email": email_err})
        elif not clean_email or len(clean_email) > 120 or not _EMAIL_RE.match(clean_email):
            raise ValidationError(
                "Vui lòng nhập địa chỉ email hợp lệ.",
                {"email": "Vui lòng nhập địa chỉ email hợp lệ."},
            )

        smtp_cfg = self.get_smtp_config()
        if sender is None and not smtp_cfg.configured:
            from .mailer import MailDeliveryError

            raise MailDeliveryError(
                "Hệ thống chưa cấu hình Gmail SMTP để gửi mã xác minh. "
                "Quản trị viên hãy vào Quản trị → Cấu hình Gmail gửi OTP để điền Gmail & Mật khẩu ứng dụng."
            )

        now = int(time.time())
        latest = self.repo.get_latest_otp(clean_email, clean_purpose)
        if latest is not None:
            elapsed = now - int(latest["created_at"])
            if 0 <= elapsed < OTP_RESEND_COOLDOWN:
                wait = OTP_RESEND_COOLDOWN - elapsed
                raise ValidationError(
                    f"Vui lòng đợi {wait} giây trước khi yêu cầu gửi lại mã OTP mới."
                )

        if clean_purpose == "register":
            existing = self.repo.get_user_by_identifier(clean_email)
            if existing is not None:
                raise ValidationError(
                    "Email này đã được đăng ký tài khoản.",
                    {"email": "Email này đã được đăng ký tài khoản."},
                )
        else:
            # Forgot password: anti-enumeration — only send if account exists and is active
            existing = self.repo.get_user_by_identifier(clean_email)
            if existing is None or existing.email != clean_email or existing.is_disabled:
                return {
                    "ok": True,
                    "sent": False,
                    "cooldown_seconds": OTP_RESEND_COOLDOWN,
                    "ttl_minutes": OTP_TTL_SECONDS // 60,
                    "message": "Nếu email này đã đăng ký, mã OTP 6 số đã được gửi tới hộp thư của bạn (kiểm tra cả mục Spam).",
                }

        code = f"{secrets.randbelow(1_000_000):06d}"
        code_hash = self._hash_otp(clean_email, clean_purpose, code)
        otp_id = self.repo.create_otp(
            email=clean_email,
            purpose=clean_purpose,
            code_hash=code_hash,
            expires_at=now + OTP_TTL_SECONDS,
            created_at=now,
        )

        send_fn = sender or send_otp_email
        try:
            send_fn(smtp_cfg, clean_email, code, clean_purpose, OTP_TTL_SECONDS // 60)
        except Exception:
            self.repo.delete_otp(otp_id)
            raise

        msg = (
            f"Đã gửi mã xác minh 6 số tới {clean_email} (hiệu lực {OTP_TTL_SECONDS // 60} phút)."
            if clean_purpose == "register"
            else "Nếu email này đã đăng ký, mã OTP 6 số đã được gửi tới hộp thư của bạn (kiểm tra cả mục Spam)."
        )
        return {
            "ok": True,
            "sent": True,
            "cooldown_seconds": OTP_RESEND_COOLDOWN,
            "ttl_minutes": OTP_TTL_SECONDS // 60,
            "message": msg,
        }

    def verify_email_otp(self, email: str, purpose: str, code: str) -> None:
        clean_email = (email or "").strip().lower()
        clean_code = "".join(str(code or "").split())
        if not _OTP_CODE_RE.match(clean_code):
            raise ValidationError(
                "Vui lòng nhập đủ mã xác minh OTP gồm 6 chữ số đã gửi về email.",
                {"otp_code": "Mã OTP phải gồm đúng 6 chữ số."},
            )

        actual_hash = self._hash_otp(clean_email, purpose, clean_code)
        status, remaining = self.repo.verify_and_consume_otp_atomic(
            clean_email,
            purpose,
            actual_hash,
            now=int(time.time()),
            max_attempts=OTP_MAX_ATTEMPTS,
        )
        if status == "missing":
            raise ValidationError(
                "Chưa có mã OTP hợp lệ cho email này. Hãy bấm 'Gửi mã OTP' trước.",
                {"otp_code": "Chưa có mã OTP hoặc mã đã được sử dụng."},
            )
        if status == "expired":
            raise ValidationError(
                "Mã xác minh OTP đã hết hạn (10 phút). Hãy bấm gửi mã mới.",
                {"otp_code": "Mã OTP đã hết hạn."},
            )
        if status == "locked":
            raise ValidationError(
                "Bạn đã nhập sai mã OTP quá 5 lần. Vui lòng yêu cầu gửi mã mới.",
                {"otp_code": "Mã OTP đã bị vô hiệu hóa do nhập sai nhiều lần."},
            )
        if status == "mismatch_locked":
            raise ValidationError(
                "Mã OTP không đúng và đã bị hủy sau 5 lần sai. Hãy gửi mã mới.",
                {"otp_code": "Sai quá 5 lần — hãy gửi lại mã mới."},
            )
        if status == "mismatch":
            raise ValidationError(
                f"Mã xác minh OTP chưa đúng (còn {remaining} lần thử).",
                {"otp_code": f"Mã OTP chưa đúng (còn {remaining} lần thử)."},
            )

    def reset_password_with_otp(self, dto: ForgotResetInputModel) -> None:
        self.verify_email_otp(dto.email, "reset", dto.otp_code)
        user = self.repo.get_user_by_identifier(dto.email)
        if user is None or user.email != dto.email:
            raise ValidationError("Không tìm thấy tài khoản tương ứng với email này.")
        if user.is_disabled:
            raise ValidationError("Tài khoản này đang bị Quản trị viên tạm khóa.")
        self.repo.update_password_hash(user.id, hash_password(dto.new_password))
        # Clear any brute-force login lockout keys for this account
        with self._rate_lock:
            for key in list(self._failed_attempts.keys()):
                if key.endswith(f":{user.email.lower()}") or key.endswith(
                    f":{user.username.lower()}"
                ):
                    self._failed_attempts.pop(key, None)

    def register(self, dto: RegisterInputModel) -> tuple[UserViewModel, str, int]:
        sec = self.get_security_settings()
        # Check duplicate email/username BEFORE consuming the registration OTP
        existing_email = self.repo.get_user_by_identifier(dto.email)
        if existing_email is not None and existing_email.email == dto.email.lower():
            raise ValidationError(
                "Email này đã được đăng ký.", {"email": "Email này đã được đăng ký."}
            )
        existing_user = self.repo.get_user_by_identifier(dto.username)
        if existing_user is not None and existing_user.username.lower() == dto.username.lower():
            raise ValidationError(
                "Tên người dùng này đã tồn tại.",
                {"username": "Tên người dùng này đã tồn tại."},
            )

        email_verified = False
        if sec.get("email_otp_required"):
            if not sec.get("smtp_configured"):
                raise ValidationError(
                    "Hệ thống bắt buộc xác minh mã OTP qua Gmail, nhưng Quản trị viên chưa cấu hình Gmail SMTP. "
                    "Hãy vào Quản trị → Cấu hình Gmail gửi mã OTP để kích hoạt.",
                    {"otp_code": "Chưa cấu hình Gmail SMTP để gửi mã xác minh."},
                )
            self.verify_email_otp(dto.email, "register", dto.otp_code)
            email_verified = True

        # First registered account automatically becomes Admin for out-of-the-box RBAC testing
        assigned_role = "Admin" if self.repo.count_users() == 0 else "User"
        pw_hash = hash_password(dto.password)
        try:
            user = self.repo.create_user(
                dto.username,
                dto.email,
                pw_hash,
                assigned_role,
                email_verified=email_verified,
            )
        except sqlite3.IntegrityError as exc:
            msg = str(exc).lower()
            if "email" in msg:
                raise ValidationError(
                    "Email này đã được đăng ký.", {"email": "Email này đã được đăng ký."}
                ) from exc
            if "username" in msg:
                raise ValidationError(
                    "Tên người dùng này đã tồn tại.",
                    {"username": "Tên người dùng này đã tồn tại."},
                ) from exc
            raise ValidationError("Tài khoản đã tồn tại.") from exc

        token, ttl = self.tokens.create_token(
            user.id, user.role, remember_me=False, token_version=user.token_version
        )
        return UserViewModel.from_entity(user), token, ttl

    def login(self, dto: LoginInputModel, client_key: str = "local") -> tuple[UserViewModel, str, int]:
        rate_key = f"{client_key}:{dto.identifier.lower()}"
        self._check_rate_limit(rate_key)

        user = self.repo.get_user_by_identifier(dto.identifier)
        if user is None or not verify_password(dto.password, user.password_hash):
            self._record_failure(rate_key)
            raise ValidationError("Email/tên đăng nhập hoặc mật khẩu không đúng.")
        if user.is_disabled:
            raise ValidationError("Tài khoản này đang bị Quản trị viên tạm khóa.")

        self._clear_failures(rate_key)
        token, ttl = self.tokens.create_token(
            user.id,
            user.role,
            remember_me=dto.remember_me,
            token_version=user.token_version,
        )
        return UserViewModel.from_entity(user), token, ttl

    def authenticate_cookie(
        self, cookie_value: str | None
    ) -> tuple[UserViewModel | None, tuple[str, int] | None]:
        """Validate session cookie against DB (including token_version revocation)."""
        if not cookie_value:
            return None, None
        payload, needs_refresh = self.tokens.verify_token(cookie_value)
        if payload is None:
            return None, None
        user = self.repo.get_user_by_id(int(payload["uid"]))
        if user is None or user.is_disabled:
            return None, None
        cookie_tv = int(payload.get("tv") or 1)
        if cookie_tv != int(user.token_version or 1):
            return None, None
        refreshed: tuple[str, int] | None = None
        if needs_refresh or payload.get("role") != user.role:
            refreshed = self.tokens.create_token(
                user.id,
                user.role,
                remember_me=bool(payload.get("rem", False)),
                token_version=user.token_version,
            )
        return UserViewModel.from_entity(user), refreshed

    def change_password(self, user_id: int, dto: ChangePasswordInputModel) -> tuple[str, int]:
        user = self.repo.get_user_by_id(user_id)
        if user is None:
            raise ValidationError("Không tìm thấy tài khoản.")
        if not verify_password(dto.current_password, user.password_hash):
            raise ValidationError(
                "Mật khẩu hiện tại không đúng.",
                {"current_password": "Mật khẩu hiện tại không đúng."},
            )
        new_tv = self.repo.update_password_hash(user.id, hash_password(dto.new_password))
        # Return fresh cookie token for the current session while invalidating all other devices
        return self.tokens.create_token(user.id, user.role, remember_me=False, token_version=new_tv)

    def set_user_role(self, actor_id: int, target_user_id: int, new_role: str) -> UserViewModel:
        if new_role not in VALID_ROLES:
            raise ValidationError("Vai trò không hợp lệ (chỉ nhận 'Admin' hoặc 'User').")
        status, updated = self.repo.update_user_role_atomic(target_user_id, new_role)
        if status == "last_admin":
            raise ValidationError("Không thể hạ quyền Quản trị viên duy nhất của hệ thống.")
        if status == "not_found" or updated is None:
            raise LookupError("Không tìm thấy người dùng.")
        return UserViewModel.from_entity(updated)

    def is_entity_using_default_admin_password(self, user: UserEntity | None) -> bool:
        """Return True if an Admin entity still uses factory default 'Admin@123'."""
        if user is None or user.role != "Admin":
            return False
        default_pw = os.environ.get("OFFICEFLOW_ADMIN_PASSWORD") or "Admin@123"
        return default_pw == "Admin@123" and verify_password("Admin@123", user.password_hash)

    def is_using_default_admin_password(self, user_id: int) -> bool:
        """Return True if an Admin user still has the factory default 'Admin@123' password."""
        return self.is_entity_using_default_admin_password(self.repo.get_user_by_id(user_id))

    def admin_reset_password(
        self, actor_id: int, target_user_id: int, new_password: str | None = None
    ) -> str:
        """Allow Admin to reset a user's forgotten password and return the temporary password."""
        target = self.repo.get_user_by_id(target_user_id)
        if target is None:
            raise LookupError("Không tìm thấy người dùng.")
        if new_password is not None and new_password.strip():
            pw = new_password.strip()
            if len(pw) < 6 or len(pw) > 100:
                raise ValidationError("Mật khẩu mới phải từ 6 đến 100 ký tự.")
        else:
            # Generate readable 10-char temporary password
            pw = f"As@{secrets.token_hex(4)}"
        self.repo.update_password_hash(target.id, hash_password(pw))
        return pw

    def admin_create_user(self, actor_id: int, data: dict[str, Any]) -> UserViewModel:
        """Allow Admin to create a new Admin or standard User account directly."""
        payload = dict(data or {})
        pw = str(payload.get("password") or "")
        if "confirm_password" not in payload:
            payload["confirm_password"] = pw
        dto = RegisterInputModel.from_dict(payload)
        raw_role = str(payload.get("role") or "User").strip()
        role = "Admin" if raw_role.lower() == "admin" else "User" if raw_role.lower() == "user" else ""
        if role not in VALID_ROLES:
            raise ValidationError("Loại tài khoản không hợp lệ (chỉ chọn Admin hoặc User).")
        try:
            entity = self.repo.create_user(
                username=dto.username,
                email=dto.email,
                password_hash=hash_password(dto.password),
                role=role,
            )
        except sqlite3.IntegrityError as exc:
            msg = str(exc).lower()
            if "email" in msg:
                raise ValidationError("Email này đã được sử dụng.", {"email": "Email đã tồn tại."}) from exc
            if "username" in msg:
                raise ValidationError("Tên người dùng này đã tồn tại.", {"username": "Tên người dùng đã tồn tại."}) from exc
            raise ValidationError("Tài khoản đã tồn tại.") from exc
        return UserViewModel.from_entity(entity)

    def set_user_disabled(self, actor_id: int, target_user_id: int, disabled: bool) -> UserViewModel:
        if actor_id == target_user_id and disabled:
            raise ValidationError("Bạn không thể tự khóa tài khoản đang đăng nhập.")
        status, updated = self.repo.set_user_disabled_atomic(target_user_id, disabled)
        if status == "last_admin":
            raise ValidationError("Không thể khóa Quản trị viên hoạt động duy nhất của hệ thống.")
        if status == "not_found" or updated is None:
            raise LookupError("Không tìm thấy người dùng.")
        return UserViewModel.from_entity(updated)

    def get_security_settings(self) -> dict[str, bool]:
        env_req = os.environ.get("OFFICEFLOW_REQUIRE_AUTH", "").strip().lower()
        if env_req in {"1", "true", "yes"}:
            require_auth = True
        else:
            require_auth = self.repo.get_setting("require_auth", "0") == "1"
        allow_reg = self.repo.get_setting("allow_registration", "1") != "0"
        smtp_configured = self.get_smtp_config().configured
        raw_otp = self.repo.get_setting("require_email_otp", "")
        if raw_otp == "":
            # If SMTP was provided via env vars, require OTP automatically; otherwise off until configured
            require_email_otp = smtp_configured
        else:
            require_email_otp = raw_otp == "1"
        return {
            "require_auth": require_auth,
            "allow_registration": allow_reg,
            "smtp_configured": smtp_configured,
            "require_email_otp": require_email_otp,
            "email_otp_required": bool(require_email_otp),
        }

    def update_security_settings(
        self,
        *,
        require_auth: bool | None = None,
        allow_registration: bool | None = None,
        require_email_otp: bool | None = None,
    ) -> dict[str, bool]:
        if require_auth is not None:
            self.repo.set_setting("require_auth", "1" if require_auth else "0")
        if allow_registration is not None:
            self.repo.set_setting("allow_registration", "1" if allow_registration else "0")
        if require_email_otp is not None:
            self.repo.set_setting("require_email_otp", "1" if require_email_otp else "0")
        return self.get_security_settings()

    def delete_user(self, actor_id: int, target_user_id: int) -> bool:
        if actor_id == target_user_id:
            raise ValidationError("Bạn không thể tự xóa tài khoản đang đăng nhập.")
        status = self.repo.delete_user_atomic(target_user_id)
        if status == "not_found":
            raise LookupError("Không tìm thấy người dùng.")
        if status == "last_admin":
            raise ValidationError("Không thể xóa Quản trị viên duy nhất của hệ thống.")
        return True
