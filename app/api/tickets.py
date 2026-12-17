"""Endpoint tiket servis: pembuatan, daftar, detail, approval, nota.

Mencakup UC-06 (buat tiket), UC-07 (respon approval), UC-13 (nota digital).
"""

from decimal import Decimal

from flask import Blueprint, g, jsonify, request
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import (
    APPROVAL_APPROVED,
    APPROVAL_PENDING,
    APPROVAL_REJECTED,
    EVENT_CREATED,
    EVENT_ITEM_APPROVED,
    EVENT_ITEM_REJECTED,
    ITEM_ESTIMASI,
    Part,
    ROLE_ADMIN,
    ROLE_CUSTOMER,
    ROLE_MEKANIK,
    Service,
    STATUS_DIBATALKAN,
    STATUS_MENUNGGU,
    STATUS_SELESAI,
    Ticket,
    TicketItem,
    Vehicle,
    log_event,
    money,
)
from ..pagination import paginate
from ..queries import ticket_query
from ..security import ApiError, auth_required, roles_required
from ..timeutils import now_wita
from ..utils import as_int, clean, json_body, require


bp = Blueprint("tickets", __name__, url_prefix="/api/tickets")


def generate_ticket_code() -> str:
    """Buat nomor tiket berurutan berdasarkan nomor terbesar hari itu.

    Pemanggil tetap harus siap menerima IntegrityError: antara query dan commit
    selalu ada celah race. `create_ticket()` mengulang transaksi beberapa kali
    bila nomor yang dihasilkan ternyata sudah dipakai request lain.
    """
    prefix = f"BISA-{now_wita().strftime('%y%m%d')}-"
    last = (
        db.session.query(func.max(Ticket.code))
        .filter(Ticket.code.like(f"{prefix}%"))
        .scalar()
    )
    start = 1
    if last:
        try:
            start = int(str(last).rsplit("-", 1)[-1]) + 1
        except (TypeError, ValueError):
            start = 1

    for number in range(start, start + 1000):
        code = f"{prefix}{number:03d}"
        if not Ticket.query.filter_by(code=code).first():
            return code
    raise ApiError("Tidak dapat membuat nomor tiket baru. Coba lagi.", 409)


def get_ticket_or_404(ticket_id: int) -> Ticket:
    ticket = db.session.get(Ticket, ticket_id)
    if not ticket:
        raise ApiError("Tiket servis tidak ditemukan.", 404)
    return ticket


def ensure_can_view(ticket: Ticket, user) -> None:
    if user.role == ROLE_CUSTOMER and ticket.customer_id != user.id:
        raise ApiError("Anda tidak berhak melihat tiket ini.", 403)
    if user.role == ROLE_MEKANIK and ticket.mechanic_id not in (None, user.id):
        raise ApiError("Tiket ini sedang dikerjakan mekanik lain.", 403)


def _notify_pending(ticket: Ticket) -> int:
    return len([i for i in ticket.items if i.approval_status == APPROVAL_PENDING])


@bp.get("")
@auth_required
def list_tickets():
    user = g.current_user
    query = ticket_query()

    if user.role == ROLE_CUSTOMER:
        query = query.filter(Ticket.customer_id == user.id)
    elif user.role == ROLE_MEKANIK:
        mine = request.args.get("scope") == "mine"
        if mine:
            query = query.filter(Ticket.mechanic_id == user.id)
        else:
            query = query.filter(
                db.or_(
                    Ticket.mechanic_id == user.id,
                    Ticket.mechanic_id.is_(None),
                    Ticket.status != STATUS_MENUNGGU,
                )
            )

    status = clean(request.args.get("status"))
    if status:
        query = query.filter(Ticket.status == status)

    tickets, meta = paginate(query.order_by(Ticket.created_at.desc()))
    return jsonify({"tickets": [t.to_dict() for t in tickets], "meta": meta})


@bp.get("/<int:ticket_id>")
@auth_required
def ticket_detail(ticket_id: int):
    ticket = ticket_query(detail=True).filter_by(id=ticket_id).first()
    if not ticket:
        raise ApiError("Tiket servis tidak ditemukan.", 404)
    ensure_can_view(ticket, g.current_user)
    return jsonify({"ticket": ticket.to_dict(detail=True)})


@bp.post("")
@roles_required(ROLE_CUSTOMER)
def create_ticket():
    """UC-06: customer membuat tiket dari hasil estimasi AI."""
    user = g.current_user
    data = json_body()
    require(
        data,
        [
            ("vehicle_id", "Kendaraan"),
            ("complaint", "Keluhan"),
        ],
    )

    vehicle = db.session.get(Vehicle, as_int(data["vehicle_id"], "Kendaraan"))
    if not vehicle or vehicle.user_id != user.id:
        raise ApiError("Kendaraan tidak ditemukan pada akun Anda.", 404)

    complaint = clean(data["complaint"])
    if len(complaint) < 10:
        raise ApiError(
            "Ceritakan keluhan minimal 10 karakter agar mekanik paham.",
            400,
            {"complaint": "Keluhan terlalu singkat."},
        )

    if not vehicle.plate_number:
        raise ApiError("Plat nomor wajib diisi.", 400, {"plate_number": "Plat nomor wajib diisi."})

    items_payload = data.get("items") or []
    if not isinstance(items_payload, list) or not items_payload:
        raise ApiError("Estimasi biaya belum tersedia. Jalankan analisis keluhan dahulu.", 400)

    # Simpan data yang stabil; objek ORM bisa kedaluwarsa setelah rollback.
    user_id = user.id
    vehicle_id = vehicle.id
    plate_number = vehicle.plate_number

    def build_ticket() -> Ticket:
        ticket = Ticket(
            code=generate_ticket_code(),
            customer_id=user_id,
            vehicle_id=vehicle_id,
            complaint=complaint,
            status=STATUS_MENUNGGU,
            estimate_min=0,
            estimate_max=0,
            total_amount=0,
        )
        db.session.add(ticket)
        db.session.flush()

        # Harga & nama item TIDAK dipercaya dari klien (NFR-06). Setiap item
        # wajib merujuk sparepart/jasa pada katalog, lalu nilainya diambil dari
        # basis data agar tagihan tidak bisa ditekan lewat body request.
        total = Decimal("0")
        for raw in items_payload:
            if not isinstance(raw, dict):
                raise ApiError(
                    "Format item estimasi tidak valid.",
                    400,
                    {"items": "Item estimasi harus berupa objek."},
                )

            qty = as_int(raw.get("qty") or 1, "Jumlah", minimum=1)
            if qty > 999:
                raise ApiError(
                    "Jumlah item maksimal 999.", 400, {"items": "Jumlah terlalu besar."}
                )

            part_id = raw.get("part_id")
            service_id = raw.get("service_id")

            if part_id:
                part = db.session.get(Part, as_int(part_id, "Sparepart"))
                if not part:
                    raise ApiError(
                        "Sparepart pada estimasi tidak ditemukan.",
                        404,
                        {"items": "Sparepart tidak ditemukan."},
                    )
                if not part.is_active:
                    raise ApiError(
                        "Sparepart pada estimasi sudah tidak aktif.",
                        409,
                        {"items": "Sparepart sudah dinonaktifkan."},
                    )
                item = TicketItem(
                    ticket_id=ticket.id,
                    kind="part",
                    part_id=part.id,
                    name=part.name[:160],
                    qty=qty,
                    unit_price=part.price,
                    source=ITEM_ESTIMASI,
                    approval_status=APPROVAL_APPROVED,
                )
                total += Decimal(part.price) * qty
            elif service_id:
                service = db.session.get(Service, as_int(service_id, "Jasa"))
                if not service:
                    raise ApiError(
                        "Jasa pada estimasi tidak ditemukan.",
                        404,
                        {"items": "Jasa tidak ditemukan."},
                    )
                if not service.is_active:
                    raise ApiError(
                        "Jasa pada estimasi sudah tidak aktif.",
                        409,
                        {"items": "Jasa sudah dinonaktifkan."},
                    )
                item = TicketItem(
                    ticket_id=ticket.id,
                    kind="service",
                    service_id=service.id,
                    name=service.name[:160],
                    qty=qty,
                    unit_price=service.price,
                    source=ITEM_ESTIMASI,
                    approval_status=APPROVAL_APPROVED,
                )
                total += Decimal(service.price) * qty
            else:
                raise ApiError(
                    "Item estimasi harus merujuk sparepart atau jasa pada katalog.",
                    400,
                    {"items": "Item tanpa referensi katalog tidak diterima."},
                )

            db.session.add(item)

        # Estimasi awal diturunkan dari total resmi, bukan angka kiriman klien.
        ticket.estimate_min = money(total * Decimal("0.95"))
        ticket.estimate_max = money(total * Decimal("1.15"))
        ticket.total_amount = total

        log_event(
            ticket,
            EVENT_CREATED,
            f"Tiket dibuat untuk {plate_number} dari hasil analisis keluhan.",
            user,
        )
        return ticket

    # Nomor tiket berbasis urutan selalu punya celah race. Ulangi transaksi
    # bila unique constraint menolak nomor yang baru saja dibuat request lain.
    ticket = None
    for attempt in range(5):
        try:
            ticket = build_ticket()
            db.session.commit()
            break
        except IntegrityError:
            db.session.rollback()
            if attempt == 4:
                raise ApiError(
                    "Nomor tiket bentrok karena banyak permintaan bersamaan. "
                    "Silakan coba lagi.",
                    409,
                )

    # Setelah commit, relasi dimuat ulang dengan eager loading agar respons
    # tidak memicu N+1 dan tetap konsisten dengan data yang tersimpan.
    ticket = ticket_query(detail=True).filter_by(id=ticket.id).one()
    return (
        jsonify(
            {
                "message": f"Tiket servis {ticket.code} berhasil dibuat.",
                "ticket": ticket.to_dict(detail=True),
            }
        ),
        201,
    )


@bp.post("/<int:ticket_id>/decision")
@roles_required(ROLE_CUSTOMER)
def decide_item(ticket_id: int):
    """UC-07: customer menyetujui/menolak item tambahan."""
    user = g.current_user
    ticket = get_ticket_or_404(ticket_id)
    if ticket.customer_id != user.id:
        raise ApiError("Anda tidak berhak merespons tiket ini.", 403)
    if ticket.status in (STATUS_SELESAI, STATUS_DIBATALKAN):
        raise ApiError("Tiket sudah ditutup dan tidak bisa diubah.", 409)

    data = json_body()
    require(data, [("item_id", "Item"), ("decision", "Keputusan")])
    decision = clean(data["decision"]).lower()
    if decision not in (APPROVAL_APPROVED, APPROVAL_REJECTED):
        raise ApiError("Keputusan harus 'approved' atau 'rejected'.", 400)

    item = db.session.get(TicketItem, as_int(data["item_id"], "Item"))
    if not item or item.ticket_id != ticket.id:
        raise ApiError("Item tidak ditemukan pada tiket ini.", 404)
    if item.approval_status != APPROVAL_PENDING:
        raise ApiError("Item ini sudah direspons sebelumnya.", 409)

    item_name = item.name
    item_subtotal = item.subtotal

    # Update bersyarat: hanya berhasil bila item masih `pending`. Dua klik
    # "Setuju" yang datang bersamaan tidak bisa mengubah total dua kali.
    changed = TicketItem.query.filter_by(
        id=item.id, ticket_id=ticket.id, approval_status=APPROVAL_PENDING
    ).update({TicketItem.approval_status: decision}, synchronize_session="fetch")
    if changed != 1:
        db.session.rollback()
        raise ApiError("Item ini sudah direspons sebelumnya.", 409)

    ticket.recalculate_total()

    label = "disetujui" if decision == APPROVAL_APPROVED else "ditolak"
    log_event(
        ticket,
        EVENT_ITEM_APPROVED if decision == APPROVAL_APPROVED else EVENT_ITEM_REJECTED,
        f"Customer {label} item '{item_name}' (Rp {money(item_subtotal):,.0f}).".replace(
            ",", "."
        ),
        user,
    )
    db.session.commit()
    ticket = ticket_query(detail=True).filter_by(id=ticket.id).one()

    return jsonify(
        {
            "message": f"Item '{item_name}' {label}. Total tagihan diperbarui.",
            "ticket": ticket.to_dict(detail=True),
        }
    )


@bp.get("/<int:ticket_id>/nota")
@auth_required
def nota(ticket_id: int):
    """UC-13: data nota digital (dipakai untuk pratinjau & cetak)."""
    ticket = ticket_query(detail=True).filter_by(id=ticket_id).first()
    if not ticket:
        raise ApiError("Tiket servis tidak ditemukan.", 404)
    user = g.current_user
    if user.role == ROLE_CUSTOMER and ticket.customer_id != user.id:
        raise ApiError("Anda tidak berhak melihat nota ini.", 403)
    if user.role == ROLE_MEKANIK:
        raise ApiError("Nota hanya dapat diakses customer dan admin.", 403)
    if ticket.status != STATUS_SELESAI:
        raise ApiError("Nota belum tersedia. Selesaikan pembayaran terlebih dahulu.", 409)

    items = [i.to_dict() for i in ticket.items if i.approval_status != APPROVAL_REJECTED]
    return jsonify(
        {
            "nota": {
                "invoice_number": ticket.invoice_number,
                "ticket_code": ticket.code,
                "issued_at": (ticket.paid_at or ticket.updated_at).isoformat(),
                "customer": ticket.customer.to_dict(include_contact=True),
                "vehicle": ticket.vehicle.to_dict(),
                "mechanic": ticket.mechanic.name if ticket.mechanic else "-",
                "complaint": ticket.complaint,
                "items": items,
                "total": money(ticket.total_amount),
                "payment_method": ticket.payment_method,
                "estimate_min": money(ticket.estimate_min),
                "estimate_max": money(ticket.estimate_max),
            }
        }
    )
