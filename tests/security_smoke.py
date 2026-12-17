"""Uji keamanan autentikasi BISA (JWT, Bcrypt, rate limit, header).

Jalankan dari folder mana pun:
    python tests/security_smoke.py

Setiap skenario memakai alamat IP berbeda agar penghitung rate limit antar
skenario tidak saling mengganggu.
"""

import base64
import json
import os
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

SECURITY_DB = Path(__file__).resolve().parent / ".security-smoke.db"
try:
    SECURITY_DB.unlink()
except FileNotFoundError:
    pass

os.environ["DB_ENGINE"] = "sqlite"
os.environ["DATABASE_URL"] = f"sqlite:///{SECURITY_DB.as_posix()}"
os.environ["AUTO_SEED"] = "true"

import jwt  # noqa: E402

from app import create_app  # noqa: E402
from app.api.admin import _csv_cell  # noqa: E402
from app.config import Config  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import Part, User  # noqa: E402
from app.security import hash_password  # noqa: E402

app = create_app()
app.config["TESTING"] = True
client = app.test_client()

failures = []


def check(name, condition, detail=""):
    print(("PASS " if condition else "FAIL ") + name + ("" if condition else f" -> {detail}"))
    if not condition:
        failures.append(name)


def call(method, path, token=None, ip="10.10.0.1", **kw):
    headers = kw.pop("headers", {})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    resp = getattr(client, method)(
        path, headers=headers, environ_base={"REMOTE_ADDR": ip}, **kw
    )
    try:
        body = resp.get_json()
    except Exception:
        body = resp.data[:200]
    return resp.status_code, body, resp.headers


def register(email, password="Rahasia#123", ip="10.10.0.1", **extra):
    payload = {"name": "Uji Keamanan", "email": email, "password": password}
    payload.update(extra)
    code, body, _ = call("post", "/api/auth/register", ip=ip, json=payload)
    return code, body


def login(email, password, ip="10.10.0.1"):
    code, body, _ = call(
        "post", "/api/auth/login", ip=ip, json={"email": email, "password": password}
    )
    return code, body


# ---------------------------------------------------------------- Happy path
code, body = login("budi@bisa.id", "Customer#123")
check("login valid mengembalikan token", code == 200 and body.get("token"), body)
customer_token = body.get("token")

code, body, headers = call("get", "/api/auth/me", customer_token)
check("token valid bisa akses /me", code == 200 and body["user"]["role"] == "customer", body)
check("respons API tidak di-cache", headers.get("Cache-Control") == "no-store", dict(headers))

# ------------------------------------------------------------------ SQL inj.
code, body = login("' OR 1=1 --", "x", ip="10.10.0.2")
check("SQL injection login ditolak 401", code == 401, body)
code, body = login("admin@bisa.id'--", "x", ip="10.10.0.3")
check("SQL injection tanpa password ditolak", code == 401, body)

# ------------------------------------------------------------ Kebijakan sandi
for weak in ("12345678", "password1", "semuaHurufTanpaAngka"):
    code, body = register(f"lemah-{weak[:6]}@bisa.id", weak, ip="10.10.0.4")
    check(f"password lemah '{weak}' ditolak", code == 400, body)

code, body = register("panjang@bisa.id", "A1" + "x" * 80, ip="10.10.0.5")
check("password >72 byte ditolak", code == 400, body)

code, body = register("kuat@bisa.id", "Rahasia#123", ip="10.10.0.6")
check("password kuat diterima", code == 201, body)

# ------------------------------------------------------- Mass assignment role
code, body = register(
    "escalate@bisa.id", "Rahasia#123", ip="10.10.0.7", role="admin", is_active=True
)
check("registrasi dengan role=admin tetap 201", code == 201, body)
code, body = login("escalate@bisa.id", "Rahasia#123", ip="10.10.0.8")
check("role tetap customer (mass assignment gagal)", code == 200 and body["user"]["role"] == "customer", body)

# ------------------------------------------------------------------- JWT abuse
code, body, _ = call(
    "get",
    "/api/admin/parts",
    jwt.encode(
        {**jwt.decode(customer_token, options={"verify_signature": False}), "role": "admin"},
        "attacker-secret-key-yang-cukup-panjang-32byte",
        algorithm="HS256",
    ),
)
check("JWT dengan signature palsu ditolak", code == 401, body)


def _b64(data: dict) -> str:
    raw = json.dumps(data, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


unsigned = (
    _b64({"alg": "none", "typ": "JWT"})
    + "."
    + _b64({"sub": "1", "role": "admin", "jti": "x", "pwh": "y", "exp": 9999999999})
    + "."
)
code, body, _ = call("get", "/api/admin/parts", unsigned)
check("JWT alg=none ditolak", code == 401, body)

real_secret = app.config["JWT_SECRET"]
forged = jwt.encode({"sub": "abc", "role": "admin", "jti": "abc", "pwh": "x"}, real_secret, algorithm="HS256")
code, body, _ = call("get", "/api/admin/parts", forged)
check("sub non-numerik ditolak tanpa 500", code == 401, body)

legacy = jwt.encode(
    {"sub": "1", "role": "admin", "name": "Lama", "exp": 9999999999}, real_secret, algorithm="HS256"
)
code, body, _ = call("get", "/api/admin/parts", legacy)
check("token lama tanpa jti ditolak", code == 401, body)

# ---------------------------------------------------------------- Revokasi
code, body = login("kuat@bisa.id", "Rahasia#123", ip="10.10.0.9")
revoke_token_value = body.get("token")
code, body, _ = call("post", "/api/auth/logout", revoke_token_value, ip="10.10.0.9")
check("logout berhasil", code == 200, body)
code, body, _ = call("get", "/api/auth/me", revoke_token_value, ip="10.10.0.9")
check("token setelah logout langsung ditolak", code == 401, body)

# Ganti kata sandi harus membatalkan token lama (claim pwh berubah).
code, _ = register("gantipass@bisa.id", "Rahasia#123", ip="10.10.0.10")
code, body = login("gantipass@bisa.id", "Rahasia#123", ip="10.10.0.10")
old_password_token = body.get("token")
with app.app_context():
    user = User.query.filter_by(email="gantipass@bisa.id").first()
    user.password_hash = hash_password("Ganti#2024")
    db.session.commit()
code, body, _ = call("get", "/api/auth/me", old_password_token, ip="10.10.0.10")
check("ganti password membatalkan token lain", code == 401, body)

# Akun dinonaktifkan harus langsung kehilangan akses.
code, body = login("escalate@bisa.id", "Rahasia#123", ip="10.10.0.11")
deactivate_token = body.get("token")
with app.app_context():
    user = User.query.filter_by(email="escalate@bisa.id").first()
    user.is_active = False
    db.session.commit()
code, body, _ = call("get", "/api/auth/me", deactivate_token, ip="10.10.0.11")
check("akun nonaktif langsung ditolak", code == 401, body)

# ------------------------------------------------------------ Rate limiting
code, _ = register("kunci@bisa.id", "Rahasia#123", ip="10.10.0.12")
check("akun untuk uji lockout dibuat", code == 201)

for attempt in range(1, 6):
    code, body = login("kunci@bisa.id", "Salah#123", ip="10.10.0.13")
    check(f"percobaan gagal ke-{attempt} = 401", code == 401, body)

code, body = login("kunci@bisa.id", "Rahasia#123", ip="10.10.0.13")
check("password benar tetap 429 saat terkunci", code == 429, body)

code, body, headers = call(
    "post", "/api/auth/login", ip="10.10.0.13", json={"email": "kunci@bisa.id", "password": "x"}
)
check("respons 429 menyertakan Retry-After", code == 429 and headers.get("Retry-After"), dict(headers))

# Batas per IP: turunkan sementara agar cepat diuji.
original_ip_limit = app.config["LOGIN_IP_MAX_ATTEMPTS"]
app.config["LOGIN_IP_MAX_ATTEMPTS"] = 3
for index in range(3):
    code, _ = login(f"tidak-ada-{index}@bisa.id", "Salah#123", ip="10.10.0.14")
    check(f"percobaan IP ke-{index + 1} = 401", code == 401)
code, body = login("tidak-ada-lagi@bisa.id", "Salah#123", ip="10.10.0.14")
check("batas per IP menghasilkan 429", code == 429, body)
app.config["LOGIN_IP_MAX_ATTEMPTS"] = original_ip_limit

# ------------------------------------------------------------ Percaya proxy
# Di belakang Nginx/Waitress semua request berasal dari IP proxy. Dengan
# TRUST_PROXY=1, ProxyFix memakai X-Forwarded-For sehingga tiap klien punya
# kuota sendiri; tanpa itu satu penyerang bisa mengunci login semua pengguna.
app.config["LOGIN_IP_MAX_ATTEMPTS"] = 2
no_proxy_codes = [
    call(
        "post",
        "/api/auth/login",
        ip="127.0.0.1",
        headers={"X-Forwarded-For": f"198.51.100.{index}"},
        json={"email": f"tanpa-proxy-{index}@bisa.id", "password": "Salah#123"},
    )[0]
    for index in range(1, 4)
]
check(
    "TRUST_PROXY mati: X-Forwarded-For diabaikan",
    no_proxy_codes == [401, 401, 429],
    no_proxy_codes,
)
app.config["LOGIN_IP_MAX_ATTEMPTS"] = original_ip_limit


class TrustedProxyConfig(Config):
    TRUST_PROXY = True
    LOGIN_IP_MAX_ATTEMPTS = 2
    LOGIN_IP_WINDOW_SECONDS = 60


proxy_app = create_app(TrustedProxyConfig)
proxy_app.config["TESTING"] = True
proxy_client = proxy_app.test_client()


def proxy_login(email, forwarded_ip):
    resp = proxy_client.post(
        "/api/auth/login",
        json={"email": email, "password": "Salah#123"},
        headers={"X-Forwarded-For": forwarded_ip},
    )
    return resp.status_code


proxy_codes = [
    proxy_login(f"proxy-{index}@bisa.id", "203.0.113.10") for index in range(1, 4)
]
check(
    "TRUST_PROXY aktif: kuota mengikuti X-Forwarded-For",
    proxy_codes == [401, 401, 429],
    proxy_codes,
)
other_ip_code = proxy_login("proxy-lain@bisa.id", "203.0.113.11")
check("TRUST_PROXY aktif: IP lain tetap bisa mencoba", other_ip_code == 401, other_ip_code)

# ------------------------------------------------------------- Header aman
code, _, headers = call("get", "/api/health", ip="10.10.0.15")
check("X-Content-Type-Options aktif", headers.get("X-Content-Type-Options") == "nosniff", dict(headers))
check("X-Frame-Options aktif", headers.get("X-Frame-Options") == "DENY", dict(headers))
check("CSP aktif di halaman API", "default-src 'self'" in (headers.get("Content-Security-Policy") or ""), dict(headers))

code, _, headers = call("get", "/api/docs", ip="10.10.0.15")
csp_docs = headers.get("Content-Security-Policy") or ""
check(
    "CSP docs memakai aset lokal (tanpa CDN)",
    "https://unpkg.com" not in csp_docs and "script-src 'self'" in csp_docs,
    dict(headers),
)
check(
    "aset Swagger UI tersedia lokal",
    (PROJECT_ROOT / "static" / "vendor" / "swagger-ui" / "swagger-ui-bundle.js").exists()
    and (PROJECT_ROOT / "static" / "vendor" / "swagger-ui" / "swagger-ui.css").exists(),
    "static/vendor/swagger-ui",
)

code, _, headers = call("get", "/", ip="10.10.0.15")
check("halaman utama memakai CSP ketat", "script-src 'self'" in (headers.get("Content-Security-Policy") or ""), dict(headers))

csp_home = headers.get("Content-Security-Policy") or ""
script_src = next(
    (part.strip() for part in csp_home.split(";") if part.strip().startswith("script-src")),
    "",
)
check(
    "script-src hanya mengizinkan 'self' + domain Snap Midtrans (RF-13)",
    script_src
    in {
        "script-src 'self'",
        "script-src 'self' https://app.sandbox.midtrans.com https://app.midtrans.com",
    },
    script_src,
)

# CSP di atas memblokir handler inline dan URL javascript:, jadi keduanya tidak
# boleh muncul lagi di frontend (kalau muncul, tombolnya mati di peramban).
INLINE_HANDLER = re.compile(r"\son[a-z]{3,}\s*=\s*[\"']", re.IGNORECASE)
JAVASCRIPT_URL = re.compile(r"javascript:", re.IGNORECASE)
frontend_sources = [
    *sorted((PROJECT_ROOT / "static" / "js").rglob("*.js")),
    PROJECT_ROOT / "templates" / "index.html",
]
offenders = []
for path in frontend_sources:
    text = path.read_text(encoding="utf-8", errors="replace")
    if INLINE_HANDLER.search(text) or JAVASCRIPT_URL.search(text):
        offenders.append(path.name)
check("frontend bebas inline handler & javascript: URL", not offenders, offenders)

# ------------------------------------------------------- CSV formula inject
check("CSV injection dinetralkan", _csv_cell("=HYPERLINK(\"http://evil\")").startswith("'"), _csv_cell("=x"))
check("CSV teks biasa tidak diubah", _csv_cell("Budi Santoso") == "Budi Santoso")

# ------------------------------------------------- Integritas harga tiket
# NFR-06: harga tidak boleh bisa ditekan lewat manipulasi body request.
code, body = login("budi@bisa.id", "Customer#123", ip="10.10.0.20")
price_token = body.get("token")
code, body, _ = call("get", "/api/customer/vehicles", price_token, ip="10.10.0.20")
vehicle_id = body["vehicles"][0]["id"]
with app.app_context():
    part = Part.query.filter_by(is_active=True).first()
    part_id, part_price = part.id, float(part.price)

code, body, _ = call(
    "post",
    "/api/tickets",
    price_token,
    ip="10.10.0.20",
    json={
        "vehicle_id": vehicle_id,
        "complaint": "Uji integritas harga tiket servis",
        "items": [
            {"kind": "part", "part_id": part_id, "name": "Diubah", "qty": 1, "unit_price": 1}
        ],
    },
)
total = float(body["ticket"]["total_amount"]) if code == 201 else -1
check(
    "harga item tiket diambil dari katalog, bukan kiriman klien",
    code == 201 and abs(total - part_price) < 0.01,
    body if code != 201 else f"total={total} katalog={part_price}",
)

code, body, _ = call(
    "post",
    "/api/tickets",
    price_token,
    ip="10.10.0.20",
    json={
        "vehicle_id": vehicle_id,
        "complaint": "Uji item katalog tidak dikenal",
        "items": [{"kind": "part", "part_id": 999999, "qty": 1, "unit_price": 1}],
    },
)
check("item tiket tanpa referensi katalog ditolak", code in (400, 404), body)

# ------------------------------------------------- Konfigurasi produksi aman
class InsecureConfig(Config):
    APP_ENV = "production"
    IS_PRODUCTION = True
    SECRET_KEY = "bisa-dev-secret-key"
    JWT_SECRET = "bisa-dev-secret-key"
    AUTO_SEED = True


check("konfigurasi produksi tidak aman terdeteksi", bool(InsecureConfig.security_problems()))
try:
    create_app(InsecureConfig)
    production_blocked = False
except RuntimeError:
    production_blocked = True
check("aplikasi menolak start dengan secret default di produksi", production_blocked)

print()
print("FAILURES:", failures if failures else "none")
sys.exit(1 if failures else 0)
