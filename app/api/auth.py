"""Endpoint autentikasi (UC-01, UC-02, UC-03)."""

import re
import threading
import time
from collections import OrderedDict

from flask import Blueprint, current_app, g, jsonify, request

from ..extensions import db
from ..models import ROLE_CUSTOMER, User
from ..security import (
    ApiError,
    auth_required,
    create_token,
    hash_password,
    password_problem,
    revoke_token,
    verify_password,
)
from ..utils import clean, json_body, require

bp = Blueprint("auth", __name__, url_prefix="/api/auth")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}$")
PHONE_RE = re.compile(r"^[0-9+\-\s]{8,20}$")

# Hash tiruan agar email yang tidak terdaftar tetap melewati verifikasi Bcrypt
# dengan biaya waktu yang sama (mencegah enumerasi akun lewat timing attack).
_DUMMY_HASH = hash_password("bisa-dummy-password-9f2c")

# Penghitung percobaan gagal per email dan per IP (UC-02: kunci sementara).
# Struktur dibatasi (LRU) supaya tidak bisa dipakai menghabiskan memori.
_MAX_TRACKED_KEYS = 5000
_FAILURES: "OrderedDict[str, list[float]]" = OrderedDict()
_RATE_LOCK = threading.Lock()


def _client_ip() -> str:
    """IP klien untuk pembatasan laju.

    Nilainya `request.remote_addr`, yang otomatis berisi IP asli klien bila
    aplikasi dijalankan dengan TRUST_PROXY=1 (ProxyFix membaca
    X-Forwarded-For dari reverse proxy tepercaya). Tanpa TRUST_PROXY header itu
    sengaja diabaikan karena mudah dipalsukan klien.
    """
    return request.remote_addr or "unknown"


def _prune_locked(key: str, now: float, window: int) -> list[float]:
    stamps = [stamp for stamp in _FAILURES.get(key, ()) if now - stamp < window]
    if stamps:
        _FAILURES[key] = stamps
    else:
        _FAILURES.pop(key, None)
    return stamps


def _check_rate(key: str, limit: int, window: int, message: str, fields: dict | None = None) -> None:
    now = time.time()
    with _RATE_LOCK:
        stamps = _prune_locked(key, now, window)
    if len(stamps) >= limit:
        retry = max(1, int(window - (now - stamps[0])) + 1)
        raise ApiError(message, 429, fields, {"Retry-After": str(retry)})


def _record_failure(key: str, window: int) -> None:
    now = time.time()
    with _RATE_LOCK:
        stamps = _prune_locked(key, now, window)
        stamps.append(now)
        _FAILURES[key] = stamps
        _FAILURES.move_to_end(key)
        while len(_FAILURES) > _MAX_TRACKED_KEYS:
            _FAILURES.popitem(last=False)


def _clear_failures(key: str) -> None:
    with _RATE_LOCK:
        _FAILURES.pop(key, None)


@bp.post("/register")
def register():
    # Batasi pembuatan akun dan percobaan enumerasi email dari satu IP.
    register_key = f"register:ip:{_client_ip()}"
    _check_rate(
        register_key,
        current_app.config["REGISTER_IP_MAX_ATTEMPTS"],
        current_app.config["REGISTER_IP_WINDOW_SECONDS"],
        "Terlalu banyak percobaan pendaftaran. Coba lagi nanti.",
    )
    _record_failure(register_key, current_app.config["REGISTER_IP_WINDOW_SECONDS"])

    data = json_body()
    require(data, [("name", "Nama"), ("email", "Email"), ("password", "Kata sandi")])

    name = clean(data["name"])
    email = clean(data["email"]).lower()
    password = str(data["password"])
    phone = clean(data.get("phone"))

    errors = {}
    if len(name) < 3:
        errors["name"] = "Nama minimal 3 karakter."
    elif len(name) > 120:
        errors["name"] = "Nama maksimal 120 karakter."
    if not EMAIL_RE.match(email):
        errors["email"] = "Format email tidak valid."
    elif len(email) > 160:
        errors["email"] = "Email terlalu panjang."
    problem = password_problem(password)
    if problem:
        errors["password"] = problem
    if phone and not PHONE_RE.match(phone):
        errors["phone"] = "Nomor HP tidak valid."
    if errors:
        raise ApiError("Periksa kembali data pendaftaran.", 400, errors)

    if User.query.filter(db.func.lower(User.email) == email).first():
        raise ApiError(
            "Email tidak dapat didaftarkan. Jika Anda sudah punya akun, silakan login.",
            409,
            {"email": "Email sudah terdaftar."},
        )

    user = User(
        name=name,
        email=email,
        phone=phone or None,
        password_hash=hash_password(password),
        role=ROLE_CUSTOMER,
    )
    db.session.add(user)
    db.session.commit()

    return jsonify({"message": "Akun berhasil dibuat. Silakan login.", "user": user.to_dict()}), 201


@bp.post("/login")
def login():
    data = json_body()
    require(data, [("email", "Email"), ("password", "Kata sandi")])

    email = clean(data["email"]).lower()
    password = str(data["password"])

    ip_key = f"login:ip:{_client_ip()}"
    email_key = f"login:email:{email}"

    _check_rate(
        ip_key,
        current_app.config["LOGIN_IP_MAX_ATTEMPTS"],
        current_app.config["LOGIN_IP_WINDOW_SECONDS"],
        "Terlalu banyak percobaan login dari jaringan ini. Coba lagi nanti.",
    )
    _check_rate(
        email_key,
        current_app.config["LOGIN_MAX_ATTEMPTS"],
        current_app.config["LOGIN_LOCK_SECONDS"],
        "Terlalu banyak percobaan gagal. Coba lagi sebentar lagi.",
        {"email": "Form login dikunci sementara."},
    )

    user = User.query.filter(db.func.lower(User.email) == email).first()
    # Selalu jalankan Bcrypt, termasuk saat email tidak terdaftar, agar waktu
    # respons tidak membocorkan apakah akun ada.
    password_ok = verify_password(password, user.password_hash if user else _DUMMY_HASH)

    if not user or not password_ok:
        _record_failure(email_key, current_app.config["LOGIN_LOCK_SECONDS"])
        _record_failure(ip_key, current_app.config["LOGIN_IP_WINDOW_SECONDS"])
        raise ApiError(
            "Email atau kata sandi tidak cocok.",
            401,
            {"email": "Periksa email dan kata sandi Anda."},
        )

    if not user.is_active:
        raise ApiError("Akun Anda dinonaktifkan. Hubungi admin bengkel.", 403)

    _clear_failures(email_key)
    return jsonify({"token": create_token(user), "user": user.to_dict(include_contact=True)})


@bp.get("/me")
@auth_required
def me():
    return jsonify({"user": g.current_user.to_dict(include_contact=True)})


@bp.post("/logout")
@auth_required
def logout():
    """Cabut token di server, bukan hanya menghapusnya di klien (UC-03)."""
    revoke_token(g.jwt_payload)
    return jsonify({"message": "Anda telah keluar dari sistem."})
