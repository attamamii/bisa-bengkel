"""Integrasi pembayaran online Midtrans Snap (RF-13).

Dipakai endpoint kasir (`app/api/admin.py`), endpoint pembayaran
(`app/api/payments.py`), dan webhook notifikasi Midtrans.

Keputusan desain:
1. REST API dipanggil langsung memakai `urllib` bawaan Python — tanpa
   dependensi baru, tetap jalan di lingkungan offline untuk jalur tunai.
   Kontraknya sama dengan SDK resmi: `POST /snap/v1/transactions` dengan
   Basic Auth `base64(server_key + ":")`, dan `GET /v2/<order_id>/status`.
2. Status tiket TIDAK pernah diubah berdasarkan klaim frontend. Tiket hanya
   lunas setelah (a) webhook terverifikasi signature SHA-512-nya, atau
   (b) status ditanyakan langsung ke API Midtrans (sync) saat webhook tidak
   bisa menjangkau server lokal (mis. demo di 127.0.0.1 tanpa tunnel).
3. `finalize_ticket_payment()` adalah satu-satunya jalur melunasi tiket —
   dipakai tunai/QRIS kasir dan webhook Midtrans — supaya stok terpotong
   tepat sekali dan tidak ada dua implementasi yang bisa berbeda.
"""

import base64
import hashlib
import hmac
import json
import time
import urllib.error
import urllib.request
import uuid
from decimal import Decimal, InvalidOperation

from flask import current_app

from .extensions import db
from .models import (
    APPROVAL_APPROVED,
    APPROVAL_PENDING,
    EVENT_PAID,
    EVENT_PAYMENT_CREATED,
    EVENT_PAYMENT_FAILED,
    PAYMENT_CANCEL,
    PAYMENT_CHALLENGE,
    PAYMENT_DENY,
    PAYMENT_EXPIRE,
    PAYMENT_FAILURE,
    PAYMENT_PAID_STATUSES,
    PAYMENT_PENDING,
    PAYMENT_REFUND,
    PAYMENT_SETTLEMENT,
    Part,
    Payment,
    Ticket,
    log_event,
    money,
    utcnow,
)
from .security import ApiError
from .timeutils import now_wita

MOCK_SERVER_KEY = "SB-Mock-Server-Key-BISA-DEMO"
MOCK_CLIENT_KEY = "SB-Mock-Client-Key-BISA-DEMO"
_HTTP_TIMEOUT = 15
# Snap hanya menampilkan kanal Virtual Account (VA) sesuai kebutuhan bisnis:
# BCA, BNI, BRI, Mandiri (echannel), Permata, dan CIMB.
VA_ENABLED_PAYMENTS = [
    "bca_va",
    "bni_va",
    "bri_va",
    "echannel",
    "permata_va",
    "cimb_va",
]


# ------------------------------------------------------------------ Konfigurasi
def _cfg(key, default=None):
    return current_app.config.get(key, default)


def is_mock() -> bool:
    """Mode simulasi offline (hanya untuk demo/CI; ditolak di production)."""
    if _cfg("IS_PRODUCTION"):
        return False
    return bool(_cfg("MIDTRANS_MOCK", False))


def server_key() -> str:
    if is_mock():
        return str(_cfg("MIDTRANS_SERVER_KEY") or MOCK_SERVER_KEY)
    return str(_cfg("MIDTRANS_SERVER_KEY") or "")


def client_key() -> str:
    if is_mock():
        return str(_cfg("MIDTRANS_CLIENT_KEY") or MOCK_CLIENT_KEY)
    return str(_cfg("MIDTRANS_CLIENT_KEY") or "")


def is_production() -> bool:
    return bool(_cfg("MIDTRANS_IS_PRODUCTION", False)) and not is_mock()


def is_configured() -> bool:
    """True bila transaksi nyata bisa dibuat atau mode mock aktif.

    Membuat transaksi Snap hanya butuh Server Key. Client Key hanya dipakai
    browser untuk memuat popup snap.js; tanpa Client Key pembayaran tetap
    berfungsi lewat `redirect_url` (halaman pembayaran langsung Midtrans).
    """
    return is_mock() or bool(server_key())


def snap_js_url() -> str:
    """URL snap.js sesuai lingkungan; kosong pada mode mock / tanpa Client Key."""
    if is_mock() or not client_key():
        return ""
    host = "app.midtrans.com" if is_production() else "app.sandbox.midtrans.com"
    return f"https://{host}/snap/snap.js"


def _snap_api_url() -> str:
    host = "app.midtrans.com" if is_production() else "app.sandbox.midtrans.com"
    return f"https://{host}/snap/v1/transactions"


def _core_api_host() -> str:
    # API Core (status/expire) memakai host api.*, berbeda dari host Snap
    # app.* yang hanya untuk POST /snap/v1/transactions dan snap.js.
    return "api.midtrans.com" if is_production() else "api.sandbox.midtrans.com"


def _status_api_url(order_id: str) -> str:
    return f"https://{_core_api_host()}/v2/{order_id}/status"


def public_config() -> dict:
    """Konfigurasi aman untuk browser (client_key memang untuk publik)."""
    # snap_js_url kosong bila Client Key belum diisi: frontend memakai
    # redirect_url, bukan popup.
    return {
        "configured": is_configured(),
        "mock": is_mock(),
        "is_production": is_production(),
        "client_key": client_key() if is_configured() else "",
        "snap_js_url": snap_js_url() if is_configured() else "",
    }


# ------------------------------------------------------------------ HTTP client
def _midtrans_request(method: str, url: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    token = base64.b64encode(f"{server_key()}:".encode("utf-8")).decode("ascii")
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Authorization", f"Basic {token}")
    request.add_header("Accept", "application/json")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=_HTTP_TIMEOUT) as response:
            return json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8")[:300]
        except Exception:  # pragma: no cover - badan error tidak terbaca
            pass
        raise ApiError(
            f"Midtrans menolak permintaan ({exc.code}). Periksa Server Key/Client Key "
            f"dan mode sandbox/production. {detail}".strip(),
            502,
        ) from exc
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise ApiError(
            "Tidak dapat menghubungi server Midtrans. Periksa koneksi internet "
            "atau coba mode MIDTRANS_MOCK=1 untuk demo offline.",
            502,
        ) from exc


# ------------------------------------------------------------------ Signature
def compute_signature(order_id: str, status_code: str, gross_amount: str) -> str:
    """SHA512(order_id + status_code + gross_amount + server_key)."""
    raw = f"{order_id}{status_code}{gross_amount}{server_key()}".encode("utf-8")
    return hashlib.sha512(raw).hexdigest()


def verify_signature(notification: dict) -> bool:
    """Verifikasi `signature_key` pada webhook/status response Midtrans."""
    if not server_key():
        return False
    expected = compute_signature(
        str(notification.get("order_id") or ""),
        str(notification.get("status_code") or ""),
        str(notification.get("gross_amount") or ""),
    )
    given = str(notification.get("signature_key") or "")
    return bool(given) and hmac.compare_digest(expected, given)


def sign_notification(order_id: str, status_code: str, gross_amount) -> str:
    """Tanda tangani notifikasi (dipakai mode mock & pengujian)."""
    amount = f"{Decimal(str(gross_amount)):.2f}"
    return compute_signature(order_id, status_code, amount)


# ------------------------------------------------------------------ Status map
def map_status(notification: dict) -> str:
    """Petakan `transaction_status` (+ fraud status) Midtrans ke status Payment."""
    status = str(notification.get("transaction_status") or "").lower()
    if status == "capture":
        if str(notification.get("fraud_status") or "").lower() == "challenge":
            return PAYMENT_CHALLENGE
        return PAYMENT_SETTLEMENT
    if status == "settlement":
        return PAYMENT_SETTLEMENT
    if status == "pending":
        return PAYMENT_PENDING
    if status == "expire":
        return PAYMENT_EXPIRE
    if status == "cancel":
        return PAYMENT_CANCEL
    if status == "deny":
        return PAYMENT_DENY
    if status in ("failure",):
        return PAYMENT_FAILURE
    if status in ("refund", "partial_refund", "chargeback", "partial_chargeback"):
        return PAYMENT_REFUND
    if status == "authorize":
        # Kartu yang baru diotorisasi (belum capture): belum boleh lunas.
        return PAYMENT_PENDING
    return PAYMENT_FAILURE


# ------------------------------------------------------------------ Pelunasan
def validate_payable(ticket: Ticket) -> None:
    """Syarat tiket boleh dibayar: selesai pengerjaan, tanpa item pending."""
    if ticket.status == "selesai":
        raise ApiError("Tiket ini sudah dibayar.", 409)
    if ticket.status != "selesai_pengerjaan":
        raise ApiError(
            "Tiket belum siap dibayar. Selesaikan pengerjaan terlebih dahulu.", 409
        )
    pending = [i for i in ticket.items if i.approval_status == APPROVAL_PENDING]
    if pending:
        names = ", ".join(i.name for i in pending[:3])
        raise ApiError(
            f"Masih ada {len(pending)} item menunggu persetujuan pelanggan ({names}). "
            "Pastikan pelanggan menyetujui atau menolak item tersebut.",
            409,
        )
    ticket.recalculate_total()
    if Decimal(ticket.total_amount) <= 0:
        raise ApiError("Total tagihan Rp 0 tidak dapat dibayar lewat Midtrans.", 400)


def finalize_ticket_payment(
    ticket: Ticket, method: str, actor=None, note: str | None = None
) -> bool:
    """Lunasi tiket: potong stok, terbitkan nota, catat event. TIDAK commit.

    Pemanggil wajib memegang lock baris tiket (`with_for_update`) bila
    tersedia dan bertanggung jawab atas commit. Mengembalikan False (tanpa
    efek samping) bila tiket ternyata sudah lunas — ini yang membuat
    webhook Midtrans yang datang dua kali tidak memotong stok dua kali.
    """
    if ticket.status == "selesai":
        return False
    validate_payable(ticket)

    needed: dict[int, int] = {}
    for item in ticket.items:
        if item.kind == "part" and item.part_id and item.approval_status == APPROVAL_APPROVED:
            needed[item.part_id] = needed.get(item.part_id, 0) + item.qty

    locked_parts = {}
    # Urutan penguncian selalu naik berdasarkan id (hindari deadlock MySQL).
    for part_id in sorted(needed):
        qty = needed[part_id]
        part = Part.query.with_for_update().filter_by(id=part_id).first()
        if not part:
            raise ApiError("Sparepart pada tiket sudah tidak tersedia.", 409)
        if not part.is_active:
            raise ApiError(
                f"Sparepart {part.name} sudah dinonaktifkan. "
                "Aktifkan kembali sebelum pembayaran.",
                409,
            )
        if part.stock < qty:
            raise ApiError(
                f"Stok {part.name} tidak cukup (tersisa {part.stock}, dibutuhkan {qty}).",
                409,
            )
        locked_parts[part_id] = (part, qty)

    for part, qty in locked_parts.values():
        part.stock -= qty

    ticket.recalculate_total()
    ticket.status = "selesai"
    ticket.payment_method = method
    ticket.paid_at = utcnow()
    if not ticket.invoice_number:
        ticket.invoice_number = f"INV-{now_wita().strftime('%y%m%d')}-{ticket.id:04d}"
    message = note or (
        f"Pembayaran {method.upper()} diterima. Nota {ticket.invoice_number} diterbitkan."
    )
    log_event(ticket, EVENT_PAID, message, actor)
    return True


# ------------------------------------------------------------------ Transaksi Snap
def _new_order_id(ticket: Ticket) -> str:
    # Midtrans membatasi order_id maks. 50 karakter & harus unik per percobaan.
    return f"BISA-{ticket.id}-{int(time.time())}-{uuid.uuid4().hex[:6].upper()}"


def _snap_payload(ticket: Ticket, order_id: str, base_url: str) -> dict:
    customer = ticket.customer
    first, _, rest = (customer.name or "Pelanggan").partition(" ")
    phone = "".join(ch for ch in (customer.phone or "") if ch.isdigit() or ch == "+")
    finish_url = f"{base_url}/#/customer/tiket/{ticket.id}"
    items = [
        {
            "id": (item.part.code if item.kind == "part" and item.part else str(item.id))[:50],
            "price": int(Decimal(item.unit_price)),
            "quantity": int(item.qty),
            "name": item.name[:50],
        }
        for item in ticket.items
        if item.approval_status == APPROVAL_APPROVED
    ]
    return {
        "transaction_details": {
            "order_id": order_id,
            "gross_amount": int(Decimal(ticket.total_amount)),
        },
        "enabled_payments": list(VA_ENABLED_PAYMENTS),
        "item_details": items,
        "customer_details": {
            "first_name": first[:50],
            "last_name": rest[:50],
            "email": customer.email,
            "phone": phone[:20],
        },
        "callbacks": {"finish": finish_url, "error": finish_url, "pending": finish_url},
        "expiry": {"unit": "hours", "duration": 24},
    }


def create_midtrans_payment(ticket: Ticket, actor=None, base_url: str = "") -> Payment:
    """Buat (atau pakai ulang) transaksi Snap untuk tiket yang siap bayar.

    Transaksi `pending` dengan nominal sama dipakai ulang apa adanya —
    inilah yang membuat klik "Bayar" berulang tidak menelurkan transaksi
    yatim di dashboard Midtrans. Transaksi expire/cancel/gagal diganti
    dengan `order_id` baru. Pemanggil bertanggung jawab atas commit bila
    fungsi ini dipakai di luar endpoint pembayaran (endpoint sudah commit).
    """
    if ticket.status == "selesai":
        raise ApiError("Tiket ini sudah dibayar.", 409)
    validate_payable(ticket)

    if not is_configured():
        raise ApiError(
            "Pembayaran Midtrans belum dikonfigurasi. Isi MIDTRANS_SERVER_KEY "
            "di .env (Client Key opsional, hanya untuk popup Snap), atau "
            "aktifkan MIDTRANS_MOCK=1 untuk demo.",
            503,
        )

    gross = int(Decimal(ticket.total_amount))
    existing = ticket.latest_payment
    if (
        existing
        and existing.status == PAYMENT_PENDING
        and int(Decimal(existing.gross_amount)) == gross
    ):
        return existing

    base_url = (
        str(_cfg("MIDTRANS_BASE_URL") or base_url or "").rstrip("/")
        or "http://127.0.0.1:5000"
    )
    order_id = _new_order_id(ticket)

    if is_mock():
        payment = Payment(
            ticket_id=ticket.id,
            order_id=order_id,
            snap_token=f"mock-{uuid.uuid4().hex[:24]}",
            redirect_url=f"{base_url}/#/customer/tiket/{ticket.id}",
            status=PAYMENT_PENDING,
            midtrans_status="pending",
            gross_amount=Decimal(gross),
            raw_response=json.dumps({"mock": True, "order_id": order_id}),
        )
        db.session.add(payment)
        db.session.flush()
        log_event(
            ticket,
            EVENT_PAYMENT_CREATED,
            f"Transaksi Midtrans (simulasi) {order_id} sebesar Rp {gross:,} dibuat.".replace(",", "."),
            actor,
        )
        return payment

    payload = _snap_payload(ticket, order_id, base_url)
    result = _midtrans_request("POST", _snap_api_url(), payload)
    token = result.get("token")
    redirect_url = result.get("redirect_url")
    if not token:
        raise ApiError(
            f"Midtrans tidak mengembalikan snap_token. Respons: {result}", 502
        )

    payment = Payment(
        ticket_id=ticket.id,
        order_id=order_id,
        snap_token=token,
        redirect_url=redirect_url,
        status=PAYMENT_PENDING,
        midtrans_status="pending",
        gross_amount=Decimal(gross),
        raw_response=json.dumps(result),
    )
    db.session.add(payment)
    db.session.flush()
    log_event(
        ticket,
        EVENT_PAYMENT_CREATED,
        f"Transaksi Midtrans {order_id} sebesar Rp {money(gross):,.0f} dibuat.".replace(",", "."),
        actor,
    )
    return payment


def _expire_api_url(order_id: str) -> str:
    return f"https://{_core_api_host()}/v2/{order_id}/expire"


def cancel_pending_payment(ticket: Ticket, actor=None) -> Payment:
    """Batalkan transaksi Midtrans yang masih `pending` agar bisa ganti metode.

    Contoh kasusnya: pelanggan terlanjur memilih kanal Indomaret di halaman
    Snap sehingga kode pembayaran Indomaret terbit, lalu ingin membayar
    lewat QRIS/VA/kartu. Transaksi lama di-expire ke Midtrans (best-effort —
    bila API menolak, perubahan lokal tetap dilakukan) dan ditandai `cancel`
    di database; klik "Bayar" berikutnya otomatis membuat `order_id` baru
    karena transaksi `pending` yang bisa dipakai ulang sudah tidak ada.
    Kode pembayaran lama (mis. Indomaret) dengan demikian tidak berlaku lagi.
    """
    if ticket.status == "selesai":
        raise ApiError("Tiket ini sudah dibayar, tidak ada pembayaran untuk diganti.", 409)
    payment = ticket.latest_payment
    if not payment or payment.status != PAYMENT_PENDING:
        raise ApiError("Tidak ada transaksi Midtrans pending yang bisa diganti.", 409)

    if not is_mock() and server_key():
        try:
            result = _midtrans_request("POST", _expire_api_url(payment.order_id))
            payment.raw_response = json.dumps(result)
            payment.midtrans_status = str(result.get("transaction_status") or "expire")
        except ApiError:
            # Expire di sisi Midtrans bersifat best-effort: transaksi yang
            # sudah tidak bisa di-expire (mis. sudah settlement di kanal lain
            # beberapa detik sebelumnya) tetap ditutup lokal; webhook/status
            # berikutnya yang jujur dari Midtrans akan menimpa bila berbeda.
            payment.midtrans_status = "cancelled_by_merchant"
    else:
        payment.midtrans_status = "cancelled_by_merchant"

    payment.status = PAYMENT_CANCEL
    payment.updated_at = utcnow()
    log_event(
        ticket,
        EVENT_PAYMENT_FAILED,
        f"Transaksi Midtrans {payment.order_id} dibatalkan untuk mengganti "
        "metode pembayaran. Kode pembayaran lama tidak berlaku; silakan "
        "buat transaksi baru.",
        actor,
    )
    return payment


def _capture_api_url() -> str:
    return f"https://{_core_api_host()}/v2/capture"


def capture_transaction(transaction_id: str, gross_amount) -> dict:
    """POST /v2/capture — tangkap dana transaksi kartu yang masih `authorize`.

    Dipakai untuk pembayaran kartu yang baru terotorisasi bank tetapi belum
    berstatus `capture`/`settlement`, supaya tiket bisa dilunasi tanpa
    menunggu siklus settlement Midtrans/bank.
    """
    return _midtrans_request(
        "POST",
        _capture_api_url(),
        {
            "transaction_id": str(transaction_id),
            "gross_amount": int(Decimal(str(gross_amount))),
        },
    )


def _try_capture_authorized(notification: dict, payment: Payment) -> dict | None:
    """Capture transaksi `authorize`; kembalikan notifikasi capture bertanda tangan.

    Respons Capture API tidak membawa `signature_key`, jadi respons itu
    ditandatangani ulang dengan Server Key kita sebelum diteruskan ke
    `apply_notification()` — aman karena respons diperoleh lewat panggilan
    API ter-autentikasi (Basic Auth Server Key), bukan dari internet.
    Best-effort: kegagalan API mengembalikan None dan notifikasi authorize
    asli tetap diproses sebagai pending.
    """
    if is_mock():
        return None
    transaction_id = str(notification.get("transaction_id") or "")
    if not transaction_id:
        return None
    try:
        result = capture_transaction(transaction_id, payment.gross_amount)
    except ApiError as exc:
        current_app.logger.warning("Capture transaksi %s gagal: %s", payment.order_id, exc.message)
        return None
    status = str(result.get("transaction_status") or "").lower()
    if status not in ("capture", "settlement"):
        return None
    gross = str(result.get("gross_amount") or f"{Decimal(payment.gross_amount):.2f}")
    status_code = str(result.get("status_code") or "200")
    captured = {
        "order_id": payment.order_id,
        "status_code": status_code,
        "gross_amount": gross,
        "transaction_status": status,
        "fraud_status": result.get("fraud_status") or "accept",
        "payment_type": result.get("payment_type") or "credit_card",
        "transaction_id": result.get("transaction_id") or transaction_id,
    }
    captured["signature_key"] = sign_notification(payment.order_id, status_code, gross)
    return captured


def _settle_paid_payment(payment: Payment, ticket: Ticket) -> None:
    """Tandai payment lunas dan finalisasi tiket secara idempoten.

    Dipakai oleh webhook/Status API saat settlement maupun saat memperbaiki
    data lama yang pembayarannya sudah `settlement` tetapi tiketnya belum
    `selesai`. Pemanggil bertanggung jawab commit.
    """
    payment.status = PAYMENT_SETTLEMENT
    if ticket.status != "selesai":
        label = "simulasi " if is_mock() else ""
        finalize_ticket_payment(
            ticket,
            "midtrans",
            actor=None,
            note=(
                f"Pembayaran Midtrans ({label}{payment.payment_type or 'online'}) "
                f"sebesar Rp {money(payment.gross_amount):,.0f} diterima."
            ).replace(",", "."),
        )
    payment.paid_at = payment.paid_at or ticket.paid_at or utcnow()


def refresh_payment_status(payment: Payment) -> Payment:
    """Tarik status terbaru dari Midtrans dan terapkan bila berubah.

    Dipakai tombol "Cek status", polling halaman tiket, dan sinkronisasi
    latar belakang. Transaksi Snap yang metode bayarnya belum dipilih
    pelanggan membalas body `status_code: 404` tanpa `transaction_status`
    (bukan error HTTP) — dalam hal itu pembayaran dibiarkan pending apa
    adanya. Pemanggil bertanggung jawab atas commit.
    """
    # Self-healing: transaksi lokal yang sudah settlement tetapi tiketnya
    # belum selesai (mis. proses finalisasi terputus sebelumnya) dilunasi
    # tanpa perlu memanggil Midtrans lagi.
    if payment.status in PAYMENT_PAID_STATUSES:
        ticket = Ticket.query.with_for_update().filter_by(id=payment.ticket_id).first()
        if not ticket:
            raise ApiError("Tiket untuk transaksi ini tidak ditemukan.", 404)
        _settle_paid_payment(payment, ticket)
        return payment

    if is_mock() or payment.status != PAYMENT_PENDING:
        return payment
    fresh = fetch_transaction_status(payment.order_id)
    if not fresh.get("transaction_status"):
        current_app.logger.info(
            "sync %s: Midtrans belum punya status transaksi (status_code=%s)",
            payment.order_id,
            fresh.get("status_code"),
        )
        return payment
    if "order_id" not in fresh:
        fresh["order_id"] = payment.order_id
    if not verify_signature(fresh):
        current_app.logger.warning(
            "sync %s: signature respons GET status tidak valid "
            "(status_code=%s transaction_status=%s)",
            payment.order_id,
            fresh.get("status_code"),
            fresh.get("transaction_status"),
        )
        return payment
    current_app.logger.info(
        "sync %s: Midtrans melaporkan transaction_status=%s fraud_status=%s",
        payment.order_id,
        fresh.get("transaction_status"),
        fresh.get("fraud_status"),
    )
    return apply_notification(fresh)


def fetch_transaction_status(order_id: str) -> dict:
    """GET /v2/<order_id>/status — sumber kebenaran saat webhook tak terjangkau."""
    if is_mock():
        raise ApiError("Mode simulasi: status dibaca dari database lokal.", 400)
    return _midtrans_request("GET", _status_api_url(order_id))


# ------------------------------------------------------------------ Notifikasi
def apply_notification(notification: dict) -> Payment:
    """Terapkan satu notifikasi Midtrans ke Payment + tiket terkait.

    Signature WAJIB valid dan `gross_amount` harus sama persis dengan yang
    dicatat saat transaksi dibuat; selain itu ditolak (403/400) dan tiket
    tidak berubah. Pemanggil bertanggung jawab atas commit.
    """
    order_id = str(notification.get("order_id") or "")
    payment = Payment.query.filter_by(order_id=order_id).first()
    if not payment:
        raise ApiError("Transaksi Midtrans tidak ditemukan.", 404)
    if not verify_signature(notification):
        raise ApiError("Signature notifikasi Midtrans tidak valid.", 403)

    try:
        notified_amount = Decimal(str(notification.get("gross_amount") or ""))
    except InvalidOperation as exc:
        raise ApiError("gross_amount pada notifikasi tidak valid.", 400) from exc
    if notified_amount != Decimal(payment.gross_amount):
        raise ApiError(
            "Nominal notifikasi Midtrans tidak sama dengan tagihan tiket.", 400
        )

    # Kartu kredit dapat berhenti di `authorize` (dana diblokir bank tetapi
    # belum ditangkap). Tangkap dulu lewat Capture API; bila berhasil,
    # notifikasi capture itulah yang diterapkan (menjadi settlement lokal),
    # bukan authorize yang akan menggantung di pending selamanya.
    if str(notification.get("transaction_status") or "").lower() == "authorize":
        captured = _try_capture_authorized(notification, payment)
        if captured:
            notification = captured

    new_status = map_status(notification)
    payment.midtrans_status = str(notification.get("transaction_status") or new_status)
    payment.transaction_id = str(notification.get("transaction_id") or payment.transaction_id or "")[:64] or None
    payment.payment_type = str(notification.get("payment_type") or payment.payment_type or "")[:32] or None
    payment.raw_response = json.dumps(notification)
    payment.updated_at = utcnow()

    ticket = Ticket.query.with_for_update().filter_by(id=payment.ticket_id).first()
    if not ticket:
        raise ApiError("Tiket untuk transaksi ini tidak ditemukan.", 404)

    if new_status in PAYMENT_PAID_STATUSES:
        _settle_paid_payment(payment, ticket)
    elif new_status == PAYMENT_PENDING:
        payment.status = PAYMENT_PENDING
    else:
        payment.status = new_status
        if ticket.status != "selesai":
            log_event(
                ticket,
                EVENT_PAYMENT_FAILED,
                f"Transaksi Midtrans {payment.order_id} berakhir berstatus "
                f"{payment.midtrans_status}; tiket belum lunas dan masih bisa dibayar ulang.",
                None,
            )
    return payment
