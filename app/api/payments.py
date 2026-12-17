"""Endpoint pembayaran Midtrans Snap.

- `GET  /api/payments/midtrans/config` — client key + URL snap.js untuk browser.
- `POST /api/payments/midtrans/notification` — webhook dari server Midtrans
  (publik, tanpa JWT; keamanannya dari verifikasi signature SHA-512).
- `POST /api/tickets/<id>/payment/midtrans` — buat transaksi Snap (customer
  pemilik tiket atau admin kasir).
- `POST /api/tickets/<id>/payment/midtrans/cancel` — batalkan transaksi
  pending (mis. terlanjur pilih Indomaret) supaya bisa ganti metode bayar.
- `GET  /api/tickets/<id>/payment?sync=1` — baca status terakhir; dengan
  `sync=1` status ditanyakan langsung ke API Midtrans lalu diterapkan.
  Jalur sync penting saat demo lokal: webhook Midtrans tidak bisa menjangkau
  127.0.0.1, jadi tombol "Cek status" menyinkronkan dari sisi server.
- `POST /api/payments/sync-pending` — sinkronisasi latar belakang semua
  pembayaran pending milik pengguna (dipanggil polling frontend).
- `POST /api/tickets/<id>/payment/midtrans/mock-settle` — simulasi lunas,
  hanya aktif bila `MIDTRANS_MOCK=1` (demo offline; menolak di production).
"""

from decimal import Decimal

from flask import Blueprint, g, jsonify, request

from .. import payments as midtrans
from ..extensions import db
from ..models import (
    PAYMENT_PENDING,
    PAYMENT_SETTLEMENT,
    ROLE_ADMIN,
    ROLE_CUSTOMER,
    ROLE_MEKANIK,
    STATUS_SELESAI_PENGERJAAN,
    Payment,
    Ticket,
)
from ..queries import ticket_query
from ..security import ApiError, auth_required
from ..utils import clean

bp = Blueprint("payments", __name__)


def _ticket_payment_or_403(ticket_id: int):
    ticket = ticket_query(detail=True).filter_by(id=ticket_id).first()
    if not ticket:
        raise ApiError("Tiket servis tidak ditemukan.", 404)
    user = g.current_user
    if user.role == ROLE_CUSTOMER and ticket.customer_id != user.id:
        raise ApiError("Anda tidak berhak membayar tiket ini.", 403)
    if user.role not in (ROLE_CUSTOMER, ROLE_ADMIN):
        raise ApiError("Anda tidak memiliki hak akses untuk aksi ini.", 403)
    return ticket


@bp.get("/api/payments/midtrans/config")
def midtrans_config():
    """Konfigurasi publik Midtrans Snap untuk frontend (client key saja)."""
    return jsonify({"midtrans": midtrans.public_config()})


@bp.post("/api/payments/midtrans/notification")
def midtrans_notification():
    """Webhook notifikasi Midtrans: verifikasi signature, lalu lunasi tiket.

    Midtrans mengirim ulang notifikasi sampai mendapat HTTP 200, jadi
    endpoint ini idempoten: notifikasi settlement kedua cukup menjawab ok.
    """
    notification = request.get_json(silent=True)
    if not isinstance(notification, dict) or not notification.get("order_id"):
        raise ApiError("Format notifikasi Midtrans tidak valid.", 400)
    payment = midtrans.apply_notification(notification)
    db.session.commit()
    return jsonify(
        {
            "status": "ok",
            "order_id": payment.order_id,
            "transaction_status": payment.status,
        }
    )


@bp.post("/api/tickets/<int:ticket_id>/payment/midtrans")
@auth_required
def create_ticket_payment(ticket_id: int):
    """Buat transaksi Midtrans Snap untuk tiket yang siap dibayar (RF-13)."""
    ticket = _ticket_payment_or_403(ticket_id)
    payment = midtrans.create_midtrans_payment(
        ticket, actor=g.current_user, base_url=request.host_url
    )
    db.session.commit()
    db.session.refresh(payment)
    return (
        jsonify(
            {
                "message": "Transaksi Midtrans dibuat. Selesaikan pembayaran "
                "di halaman Midtrans, lalu kembali ke BISA.",
                "payment": payment.to_dict(),
                "midtrans": midtrans.public_config(),
            }
        ),
        201,
    )


@bp.post("/api/tickets/<int:ticket_id>/payment/midtrans/cancel")
@auth_required
def cancel_ticket_payment(ticket_id: int):
    """Batalkan transaksi pending agar pelanggan bisa ganti metode bayar.

    Mis. pelanggan terlanjur memilih Indomaret di halaman Snap lalu ingin
    membayar lewat QRIS/VA/kartu: transaksi lama di-expire, lalu panggilan
    `POST .../payment/midtrans` berikutnya membuat transaksi baru.
    """
    ticket = _ticket_payment_or_403(ticket_id)
    payment = midtrans.cancel_pending_payment(ticket, actor=g.current_user)
    db.session.commit()
    db.session.refresh(payment)
    ticket = ticket_query(detail=True).filter_by(id=ticket_id).one()
    return jsonify(
        {
            "message": "Transaksi Midtrans sebelumnya dibatalkan. Silakan "
            "buat transaksi baru dengan metode pembayaran pilihan Anda.",
            "payment": payment.to_dict(),
            "ticket": ticket.to_dict(detail=True),
        }
    )


@bp.get("/api/tickets/<int:ticket_id>/payment")
@auth_required
def ticket_payment_status(ticket_id: int):
    """Status pembayaran terakhir sebuah tiket; `?sync=1` menanya Midtrans."""
    ticket = _ticket_payment_or_403(ticket_id)
    requested_order_id = clean(request.args.get("order_id"))
    if requested_order_id:
        payment = Payment.query.filter_by(
            ticket_id=ticket.id, order_id=requested_order_id
        ).first()
        if not payment:
            raise ApiError(
                "Transaksi Midtrans untuk order_id tersebut tidak ditemukan pada tiket.",
                404,
            )
    else:
        payment = ticket.latest_payment
    sync = clean(request.args.get("sync")).lower() in {"1", "true", "yes"}

    if sync and payment and midtrans.is_configured():
        try:
            refreshed = midtrans.refresh_payment_status(payment)
        except ApiError:
            # Gagal jaringan ke Midtrans dilempar ke klien (kecuali mode mock,
            # yang statusnya memang hanya ada di database lokal).
            if not midtrans.is_mock():
                raise
            refreshed = payment
        payment = refreshed
        db.session.commit()
        db.session.refresh(payment)
        ticket = ticket_query(detail=True).filter_by(id=ticket_id).one()

    return jsonify(
        {
            "ticket": ticket.to_dict(detail=True) if sync else ticket.to_dict(),
            "payment": payment.to_dict() if payment else None,
        }
    )


@bp.post("/api/payments/sync-pending")
@auth_required
def sync_pending_payments():
    """Sinkronkan pembayaran pending milik pengguna ke API Midtrans.

    Dipanggil latar belakang oleh frontend (polling notifikasi) supaya
    status tiket berubah jadi lunas **tanpa** pelanggan harus membuka
    halaman tiketnya lagi setelah membayar di tab/halaman Midtrans.
    Customer hanya menyinkronkan tiketnya sendiri; admin semua tiket;
    mekanik tidak punya pembayaran sehingga hasilnya kosong. Maksimal 5
    transaksi per panggilan agar satu panggilan tidak menumpuk request
    eksternal.
    """
    user = g.current_user
    if user.role == ROLE_MEKANIK or not midtrans.is_configured():
        return jsonify({"results": []})

    query = Payment.query.join(Ticket, Payment.ticket_id == Ticket.id).filter(
        Payment.status.in_((PAYMENT_PENDING, PAYMENT_SETTLEMENT)),
        Ticket.status == "selesai_pengerjaan",
    )
    if user.role == ROLE_CUSTOMER:
        query = query.filter(Ticket.customer_id == user.id)
    query = query.order_by(Payment.id.desc()).limit(5)

    results = []
    for payment in query.all():
        before = payment.status
        ticket_before = payment.ticket.status if payment.ticket else None
        try:
            midtrans.refresh_payment_status(payment)
            db.session.commit()
        except ApiError:
            db.session.rollback()
            continue
        ticket = payment.ticket
        changed = payment.status != before or (
            ticket is not None and ticket.status != ticket_before
        )
        results.append(
            {
                "ticket_id": payment.ticket_id,
                "ticket_code": ticket.code if ticket else None,
                "ticket_status": ticket.status if ticket else None,
                "order_id": payment.order_id,
                "payment_status": payment.status,
                "midtrans_status": payment.midtrans_status,
                "changed": changed,
            }
        )
    return jsonify({"results": results})


@bp.post("/api/tickets/<int:ticket_id>/payment/midtrans/mock-settle")
@auth_required
def mock_settle(ticket_id: int):
    """Simulasikan pembayaran lunas — hanya bila MIDTRANS_MOCK=1 (demo/CI)."""
    if not midtrans.is_mock():
        raise ApiError("Mode simulasi Midtrans tidak aktif.", 404)
    ticket = _ticket_payment_or_403(ticket_id)
    payment = midtrans.create_midtrans_payment(
        ticket, actor=g.current_user, base_url=request.host_url
    )
    gross = f"{Decimal(payment.gross_amount):.2f}"
    notification = {
        "order_id": payment.order_id,
        "status_code": "200",
        "gross_amount": gross,
        "transaction_status": "settlement",
        "payment_type": "mock",
        "transaction_id": f"mock-tx-{payment.id}",
        "signature_key": midtrans.sign_notification(payment.order_id, "200", gross),
    }
    payment = midtrans.apply_notification(notification)
    db.session.commit()
    db.session.refresh(payment)
    ticket = ticket_query(detail=True).filter_by(id=ticket_id).one()
    return jsonify(
        {
            "message": "Pembayaran simulasi Midtrans diterima (mode demo).",
            "payment": payment.to_dict(),
            "ticket": ticket.to_dict(detail=True),
        }
    )
