"""Konfigurasi aplikasi BISA.

Satu sumber kebenaran untuk koneksi basis data, JWT, dan opsi runtime.
Basis data default mengikuti SRS (MariaDB/MySQL), namun bisa dialihkan
ke SQLite lewat DB_ENGINE=sqlite agar pengembangan tidak bergantung
pada server database yang sedang berjalan.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent

load_dotenv(PROJECT_ROOT / ".env")


def _database_uri() -> str:
    explicit = os.getenv("DATABASE_URL", "").strip()
    if explicit:
        return explicit

    engine = os.getenv("DB_ENGINE", "mysql").strip().lower()
    if engine == "sqlite":
        return f"sqlite:///{(PROJECT_ROOT / 'bisa.db').as_posix()}"

    host = os.getenv("DB_HOST", "127.0.0.1")
    port = os.getenv("DB_PORT", "3306")
    name = os.getenv("DB_NAME", "bisa")
    user = os.getenv("DB_USER", "root")
    password = os.getenv("DB_PASSWORD", "")
    return f"mysql+pymysql://{user}:{password}@{host}:{port}/{name}?charset=utf8mb4"


class Config:
    APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
    IS_PRODUCTION = APP_ENV == "production"

    SECRET_KEY = os.getenv("SECRET_KEY", "bisa-dev-secret-key")
    JWT_SECRET = os.getenv("JWT_SECRET", SECRET_KEY)
    JWT_EXPIRES_HOURS = int(os.getenv("JWT_EXPIRES_HOURS", "12"))

    SQLALCHEMY_DATABASE_URI = _database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 280}
    if not SQLALCHEMY_DATABASE_URI.startswith("sqlite"):
        # Pool eksplisit untuk MariaDB/MySQL: cukup untuk puluhan pengguna
        # bersamaan tanpa membuka koneksi tanpa batas.
        SQLALCHEMY_ENGINE_OPTIONS.update(
            pool_size=int(os.getenv("DB_POOL_SIZE", "10")),
            max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "20")),
            pool_timeout=int(os.getenv("DB_POOL_TIMEOUT", "30")),
        )

    AUTO_SEED = os.getenv("AUTO_SEED", "true").strip().lower() in {"1", "true", "yes"}
    # Di produksi/multi-worker, matikan bootstrap otomatis lalu jalankan
    # `flask init-db` sekali agar tidak ada beberapa worker yang seed bersamaan.
    SKIP_BOOTSTRAP = os.getenv("SKIP_BOOTSTRAP", "0").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    JSON_SORT_KEYS = False

    HOST = os.getenv("HOST", "127.0.0.1")
    USE_WAITRESS = os.getenv("USE_WAITRESS", "0").strip().lower() in {"1", "true", "yes"}
    WAITRESS_THREADS = int(os.getenv("WAITRESS_THREADS", "8"))

    # Set 1 HANYA bila aplikasi berada di belakang reverse proxy tepercaya
    # (Nginx/Waitress/Gunicorn). Tanpa ini X-Forwarded-For diabaikan sehingga
    # seluruh pengguna terlihat berasal dari satu IP proxy dan pembatasan laju
    # menjadi kunci bersama (satu penyerang bisa mengunci semua akun).
    TRUST_PROXY = os.getenv("TRUST_PROXY", "0").strip().lower() in {"1", "true", "yes"}

    # Batas percobaan login sebelum form dikunci sementara (UC-02).
    LOGIN_MAX_ATTEMPTS = int(os.getenv("LOGIN_MAX_ATTEMPTS", "5"))
    LOGIN_LOCK_SECONDS = int(os.getenv("LOGIN_LOCK_SECONDS", "60"))
    LOGIN_IP_MAX_ATTEMPTS = int(os.getenv("LOGIN_IP_MAX_ATTEMPTS", "30"))
    LOGIN_IP_WINDOW_SECONDS = int(os.getenv("LOGIN_IP_WINDOW_SECONDS", "300"))
    REGISTER_IP_MAX_ATTEMPTS = int(os.getenv("REGISTER_IP_MAX_ATTEMPTS", "20"))
    REGISTER_IP_WINDOW_SECONDS = int(os.getenv("REGISTER_IP_WINDOW_SECONDS", "3600"))

    # Kebijakan kata sandi (NFR-07). Bcrypt hanya membaca 72 byte pertama.
    PASSWORD_MIN_LENGTH = int(os.getenv("PASSWORD_MIN_LENGTH", "8"))
    PASSWORD_MAX_BYTES = 72

    # --- Midtrans Snap (pembayaran online RF-13) --------------------------
    # Ambil dari dashboard Midtrans: Settings > Access Keys.
    # Sandbox diawali "SB-Midtrans-Client-Key-..."/"SB-Server-Key-...";
    # production tanpa awalan "SB-". Client Key boleh tampil di browser,
    # Server Key adalah rahasia: hanya dipakai server (signature & API call).
    MIDTRANS_SERVER_KEY = os.getenv("MIDTRANS_SERVER_KEY", "").strip()
    MIDTRANS_CLIENT_KEY = os.getenv("MIDTRANS_CLIENT_KEY", "").strip()
    MIDTRANS_IS_PRODUCTION = os.getenv("MIDTRANS_IS_PRODUCTION", "0").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    # Mode simulasi offline untuk demo/CI tanpa akun Midtrans & tanpa internet.
    # Transaksi dibuat lokal, pelunasan lewat endpoint mock-settle (hanya aktif
    # bila flag ini 1) atau webhook yang ditandatangani dengan kunci simulasi.
    # TIDAK PERNAH boleh aktif di production (ditolak oleh security_problems).
    MIDTRANS_MOCK = os.getenv("MIDTRANS_MOCK", "0").strip().lower() in {"1", "true", "yes"}
    # Mengabaikan vhost reverse-proxy untuk base URL callback Snap. Kosongkan
    # agar base URL diambil dari request (host_url) saat transaksi dibuat.
    MIDTRANS_BASE_URL = os.getenv("MIDTRANS_BASE_URL", "").strip().rstrip("/")

    @classmethod
    def secret_problems(cls) -> list[str]:
        """Masalah pada kunci rahasia (berlaku juga sebagai peringatan di dev)."""
        problems: list[str] = []
        weak_markers = (
            "",
            "bisa-dev-secret-key",
            "change-me",
            "changeme",
            "secret",
            "ganti-dengan-string-acak-panjang",
            "ganti-juga-dengan-string-acak-panjang",
        )
        if cls.JWT_SECRET.strip() in weak_markers or len(cls.JWT_SECRET.strip()) < 32:
            problems.append("JWT_SECRET wajib diisi string acak minimal 32 karakter.")
        if cls.SECRET_KEY.strip() in weak_markers or len(cls.SECRET_KEY.strip()) < 32:
            problems.append("SECRET_KEY wajib diisi string acak minimal 32 karakter.")
        if cls.JWT_SECRET == cls.SECRET_KEY:
            problems.append("JWT_SECRET sebaiknya berbeda dari SECRET_KEY.")
        return problems

    @classmethod
    def security_problems(cls) -> list[str]:
        """Daftar konfigurasi yang belum layak dipakai di produksi."""
        problems = cls.secret_problems()
        if cls.AUTO_SEED:
            problems.append("AUTO_SEED harus false agar akun demo tidak dibuat di produksi.")
        if cls.MIDTRANS_MOCK:
            problems.append(
                "MIDTRANS_MOCK harus 0 di produksi: mode simulasi bisa melunaskan "
                "tiket tanpa pembayaran nyata."
            )
        if cls.MIDTRANS_IS_PRODUCTION and not cls.MIDTRANS_SERVER_KEY:
            problems.append("MIDTRANS_IS_PRODUCTION=1 tetapi MIDTRANS_SERVER_KEY masih kosong.")
        return problems

    @staticmethod
    def describe() -> str:
        uri = _database_uri()
        if uri.startswith("sqlite"):
            return f"SQLite ({uri.rsplit('/', 1)[-1]})"
        tail = uri.split("@")[-1]
        return f"MariaDB/MySQL ({tail})"
