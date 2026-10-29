"""Autentikasi JWT, hashing kata sandi, dan guard berbasis peran."""

import hashlib
import hmac
import uuid
from datetime import datetime, timedelta, timezone
from functools import wraps

import bcrypt
import jwt
from flask import current_app, g, jsonify, request
from sqlalchemy.exc import IntegrityError

from .extensions import db
from .models import RevokedToken, User

# Kata sandi yang terlalu sering dipakai; ditolak agar tidak mudah ditebak.
COMMON_PASSWORDS = {
    "12345678",
    "123456789",
    "1234567890",
    "password",
    "password1",
    "password123",
    "qwerty123",
    "admin123",
    "letmein123",
    "bisa12345",
    "bisa123456",
}


class ApiError(Exception):
    """Kesalahan API dengan status HTTP dan payload JSON yang konsisten."""

    def __init__(
        self,
        message: str,
        status: int = 400,
        fields: dict | None = None,
        headers: dict | None = None,
    ):
        super().__init__(message)
        self.message = message
        self.status = status
        self.fields = fields or {}
        self.headers = headers or {}

    def to_response(self):
        payload = {"error": self.message}
        if self.fields:
            payload["fields"] = self.fields
        response = jsonify(payload)
        response.status_code = self.status
        for name, value in self.headers.items():
            response.headers[name] = value
        return response


def hash_password(raw: str) -> str:
    """Hashing kata sandi dengan Bcrypt (NFR-07)."""
    return bcrypt.hashpw(raw.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(raw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(raw.encode("utf-8"), hashed.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def password_problem(raw: str) -> str | None:
    """Validasi kebijakan kata sandi; kembalikan pesan bila tidak lolos."""
    minimum = int(current_app.config.get("PASSWORD_MIN_LENGTH", 8))
    maximum = int(current_app.config.get("PASSWORD_MAX_BYTES", 72))

    if len(raw) < minimum:
        return f"Kata sandi minimal {minimum} karakter."
    if len(raw.encode("utf-8")) > maximum:
        return (
            f"Kata sandi maksimal {maximum} byte. Bcrypt mengabaikan karakter "
            "setelah batas itu, jadi gunakan kata sandi yang lebih pendek."
        )
    if not any(char.isalpha() for char in raw) or not any(char.isdigit() for char in raw):
        return "Kata sandi harus memuat huruf dan angka."
    if raw.lower() in COMMON_PASSWORDS:
        return "Kata sandi terlalu umum. Pilih kombinasi lain."
    return None


def _password_fingerprint(password_hash: str) -> str:
    """Sidik jari hash kata sandi agar token lama otomatis tidak berlaku.

    Nilainya bukan rahasia (turunan dari hash Bcrypt yang sudah tersimpan),
    sehingga aman ditaruh sebagai claim JWT.
    """
    return hashlib.sha256(password_hash.encode("utf-8")).hexdigest()[:16]


def create_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "role": user.role,
        "name": user.name,
        "jti": uuid.uuid4().hex,
        "pwh": _password_fingerprint(user.password_hash),
        "iat": now,
        "exp": now + timedelta(hours=current_app.config["JWT_EXPIRES_HOURS"]),
    }
    return jwt.encode(payload, current_app.config["JWT_SECRET"], algorithm="HS256")


def revoke_token(payload: dict, reason: str = "logout") -> None:
    """Masukkan jti token ke daftar cabut agar tidak bisa dipakai lagi."""
    jti = payload.get("jti")
    if not isinstance(jti, str) or not jti:
        return

    expires_at = datetime.utcnow() + timedelta(
        hours=int(current_app.config["JWT_EXPIRES_HOURS"])
    )
    exp = payload.get("exp")
    if isinstance(exp, (int, float)):
        expires_at = datetime.fromtimestamp(exp, timezone.utc).replace(tzinfo=None)

    # Bersihkan entri kedaluwarsa supaya tabel tidak tumbuh tanpa batas.
    RevokedToken.query.filter(RevokedToken.expires_at < datetime.utcnow()).delete(
        synchronize_session=False
    )

    try:
        user_id = int(payload.get("sub"))
    except (TypeError, ValueError):
        user_id = None

    db.session.add(
        RevokedToken(
            jti=jti,
            user_id=user_id,
            reason=reason,
            expires_at=expires_at,
        )
    )
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()


def _load_user_from_request() -> User | None:
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None

    token = header[7:].strip()
    if not token:
        return None

    try:
        payload = jwt.decode(
            token, current_app.config["JWT_SECRET"], algorithms=["HS256"]
        )
    except jwt.ExpiredSignatureError:
        raise ApiError("Sesi Anda sudah berakhir. Silakan login kembali.", 401)
    except jwt.InvalidTokenError:
        raise ApiError("Token tidak valid. Silakan login kembali.", 401)

    jti = payload.get("jti")
    if not isinstance(jti, str) or not jti:
        raise ApiError("Sesi tidak valid. Silakan login kembali.", 401)
    if RevokedToken.query.filter_by(jti=jti).first():
        raise ApiError("Sesi sudah berakhir. Silakan login kembali.", 401)

    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub.isdigit():
        raise ApiError("Token tidak valid. Silakan login kembali.", 401)

    user = db.session.get(User, int(sub))
    if not user or not user.is_active:
        raise ApiError("Akun tidak ditemukan atau sudah dinonaktifkan.", 401)

    expected = _password_fingerprint(user.password_hash)
    if not hmac.compare_digest(str(payload.get("pwh") or ""), expected):
        raise ApiError(
            "Sesi sudah tidak berlaku karena kata sandi berubah. Silakan login kembali.",
            401,
        )

    g.jwt_payload = payload
    return user


def auth_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = _load_user_from_request()
        if user is None:
            raise ApiError("Anda harus login untuk mengakses halaman ini.", 401)
        g.current_user = user
        return fn(*args, **kwargs)

    return wrapper


def roles_required(*roles: str):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = getattr(g, "current_user", None) or _load_user_from_request()
            if user is None:
                raise ApiError("Anda harus login untuk mengakses halaman ini.", 401)
            if user.role not in roles:
                raise ApiError("Anda tidak memiliki hak akses untuk aksi ini.", 403)
            g.current_user = user
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def current_user() -> User:
    return g.current_user
