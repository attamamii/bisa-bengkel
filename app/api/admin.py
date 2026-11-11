"""Endpoint sisi Admin: master data, pegawai, kasir, laporan pendapatan."""

from datetime import timedelta

from flask import Blueprint, Response, g, jsonify, request
from sqlalchemy import case

from ..extensions import db
from ..models import (
    APPROVAL_APPROVED,
    APPROVAL_PENDING,
    EVENT_PAID,
    PAYMENT_METHODS,
    ROLE_ADMIN,
    ROLE_CUSTOMER,
    ROLE_MEKANIK,
    STATUS_DIKERJAKAN,
    STATUS_MENUNGGU,
    STATUS_SELESAI,
    STATUS_SELESAI_PENGERJAAN,
    Part,
    Service,
    Ticket,
    TicketItem,
    User,
    Vehicle,
    log_event,
    money,
    utcnow,
)
from ..pagination import paginate
from ..queries import ticket_query
from ..security import ApiError, hash_password, password_problem, roles_required
from ..timeutils import now_wita, today_wita, wita_datetime, wita_day_of, wita_range_utc
from ..utils import as_int, as_money, clean, json_body, require

bp = Blueprint("admin", __name__, url_prefix="/api/admin")


def _period_start(period: str):
    """Awal periode laporan (hari WITA) berdasarkan parameter `period`."""
    today = today_wita()
    if period == "month":
        return today.replace(day=1), today
    if period == "week":
        return today - timedelta(days=6), today
    return today, today


def _period_bounds(period: str):
    start_day, end_day = _period_start(period)
    return start_day, end_day, *wita_range_utc(start_day, end_day + timedelta(days=1))


# ---------------------------------------------------------------- Master data
@bp.get("/parts")
@roles_required(ROLE_ADMIN)
def list_parts():
    q = clean(request.args.get("q"))
    query = Part.query
    if q:
        like = f"%{q}%"
        query = query.filter(
            db.or_(Part.name.like(like), Part.code.like(like), Part.category.like(like))
        )
    parts, meta = paginate(query.order_by(Part.name.asc()))
    return jsonify({"parts": [p.to_dict() for p in parts], "meta": meta})


@bp.post("/parts")
@roles_required(ROLE_ADMIN)
def create_part():
    data = json_body()
    require(data, [("code", "Kode"), ("name", "Nama barang"), ("price", "Harga"), ("stock", "Stok")])

    code = clean(data["code"]).upper()
    if Part.query.filter_by(code=code).first():
        raise ApiError("Kode barang sudah dipakai.", 409, {"code": "Kode sudah terdaftar."})

    part = Part(
        code=code[:24],
        name=clean(data["name"])[:140],
        category=clean(data.get("category"))[:60] or "Umum",
        unit=clean(data.get("unit"))[:20] or "pcs",
        price=as_money(data["price"], "Harga"),
        stock=as_int(data["stock"], "Stok", minimum=0),
        min_stock=as_int(data.get("min_stock") or 3, "Stok minimum", minimum=0),
        is_active=True,
    )
    db.session.add(part)
    db.session.commit()
    return jsonify({"message": "Data barang berhasil disimpan.", "part": part.to_dict()}), 201


@bp.put("/parts/<int:part_id>")
@roles_required(ROLE_ADMIN)
def update_part(part_id: int):
    part = db.session.get(Part, part_id)
    if not part:
        raise ApiError("Barang tidak ditemukan.", 404)

    data = json_body()
    if "name" in data:
        part.name = clean(data["name"])[:140] or part.name
    if "category" in data:
        part.category = clean(data["category"])[:60] or "Umum"
    if "unit" in data:
        part.unit = clean(data["unit"])[:20] or "pcs"
    if "price" in data:
        part.price = as_money(data["price"], "Harga")
    if "stock" in data:
        part.stock = as_int(data["stock"], "Stok", minimum=0)
    if "min_stock" in data:
        part.min_stock = as_int(data["min_stock"], "Stok minimum", minimum=0)
    if "is_active" in data:
        part.is_active = bool(data["is_active"])

    db.session.commit()
    return jsonify({"message": "Data barang diperbarui.", "part": part.to_dict()})


@bp.delete("/parts/<int:part_id>")
@roles_required(ROLE_ADMIN)
def delete_part(part_id: int):
    part = db.session.get(Part, part_id)
    if not part:
        raise ApiError("Barang tidak ditemukan.", 404)

    used = TicketItem.query.filter_by(part_id=part.id).count()
    if used:
        part.is_active = False
        db.session.commit()
        return jsonify(
            {
                "message": "Barang sudah dipakai pada transaksi, jadi dinonaktifkan "
                "agar riwayat nota tetap utuh."
            }
        )

    db.session.delete(part)
    db.session.commit()
    return jsonify({"message": "Barang dihapus."})


@bp.get("/services")
@roles_required(ROLE_ADMIN)
def list_services():
    services, meta = paginate(Service.query.order_by(Service.name.asc()))
    return jsonify({"services": [s.to_dict() for s in services], "meta": meta})


@bp.post("/services")
@roles_required(ROLE_ADMIN)
def create_service():
    data = json_body()
    require(data, [("code", "Kode"), ("name", "Nama jasa"), ("price", "Tarif")])

    code = clean(data["code"]).upper()
    if Service.query.filter_by(code=code).first():
        raise ApiError("Kode jasa sudah dipakai.", 409, {"code": "Kode sudah terdaftar."})

    service = Service(
        code=code[:24],
        name=clean(data["name"])[:140],
        category=clean(data.get("category"))[:60] or "Umum",
        price=as_money(data["price"], "Tarif"),
        is_active=True,
    )
    db.session.add(service)
    db.session.commit()
    return jsonify({"message": "Data jasa berhasil disimpan.", "service": service.to_dict()}), 201


@bp.put("/services/<int:service_id>")
@roles_required(ROLE_ADMIN)
def update_service(service_id: int):
    service = db.session.get(Service, service_id)
    if not service:
        raise ApiError("Jasa tidak ditemukan.", 404)

    data = json_body()
    if "name" in data:
        service.name = clean(data["name"])[:140] or service.name
    if "category" in data:
        service.category = clean(data["category"])[:60] or "Umum"
    if "price" in data:
        service.price = as_money(data["price"], "Tarif")
    if "is_active" in data:
        service.is_active = bool(data["is_active"])

    db.session.commit()
    return jsonify({"message": "Data jasa diperbarui.", "service": service.to_dict()})


# ------------------------------------------------------------------ Pegawai
@bp.get("/mechanics")
@roles_required(ROLE_ADMIN)
def list_mechanics():
    mechanics = User.query.filter_by(role=ROLE_MEKANIK).order_by(User.name.asc()).all()
    # Satu query agregat untuk semua mekanik, bukan satu COUNT per mekanik.
    counts = dict(
        db.session.query(Ticket.mechanic_id, db.func.count(Ticket.id))
        .filter(
            Ticket.mechanic_id.isnot(None),
            Ticket.status.in_((STATUS_DIKERJAKAN, STATUS_MENUNGGU)),
        )
        .group_by(Ticket.mechanic_id)
        .all()
    )
    data = []
    for mech in mechanics:
        item = mech.to_dict(include_contact=True)
        item["active_tickets"] = counts.get(mech.id, 0)
        data.append(item)
    return jsonify({"mechanics": data})


@bp.post("/mechanics")
@roles_required(ROLE_ADMIN)
def create_mechanic():
    data = json_body()
    require(data, [("name", "Nama"), ("email", "Email"), ("password", "Kata sandi")])

    email = clean(data["email"]).lower()
    if User.query.filter(db.func.lower(User.email) == email).first():
        raise ApiError(
            "Email sudah digunakan oleh pengguna lain.",
            409,
            {"email": "Email sudah terdaftar."},
        )

    password = str(data["password"])
    problem = password_problem(password)
    if problem:
        raise ApiError(problem, 400, {"password": problem})

    mech = User(
        name=clean(data["name"])[:120],
        email=email,
        phone=clean(data.get("phone")) or None,
        password_hash=hash_password(password),
        role=ROLE_MEKANIK,
        is_active=True,
    )
    db.session.add(mech)
    db.session.commit()
    return jsonify({"message": "Akun mekanik berhasil dibuat.", "mechanic": mech.to_dict(True)}), 201


@bp.put("/mechanics/<int:user_id>")
@roles_required(ROLE_ADMIN)
def update_mechanic(user_id: int):
    mech = db.session.get(User, user_id)
    if not mech or mech.role != ROLE_MEKANIK:
        raise ApiError("Akun mekanik tidak ditemukan.", 404)

    data = json_body()
    if "name" in data:
        mech.name = clean(data["name"])[:120] or mech.name
    if "phone" in data:
        mech.phone = clean(data["phone"]) or None
    if "is_active" in data:
        mech.is_active = bool(data["is_active"])
    if data.get("password"):
        password = str(data["password"])
        problem = password_problem(password)
        if problem:
            raise ApiError(problem, 400, {"password": problem})
        mech.password_hash = hash_password(password)

    db.session.commit()
    return jsonify({"message": "Akun mekanik diperbarui.", "mechanic": mech.to_dict(True)})


# --------------------------------------------------------------------- Kasir
@bp.get("/cashier")
@roles_required(ROLE_ADMIN)
def cashier_queue():
    tickets, meta = paginate(
        ticket_query(detail=True)
        .filter(Ticket.status == STATUS_SELESAI_PENGERJAAN)
        .order_by(Ticket.updated_at.asc())
    )
    return jsonify(
        {"tickets": [t.to_dict(detail=True) for t in tickets], "meta": meta}
    )


@bp.post("/cashier/<int:ticket_id>/pay")
@roles_required(ROLE_ADMIN)
def pay(ticket_id: int):
    """UC-12 + RF-14: selesaikan transaksi dan potong stok otomatis.

    Baris tiket dikunci (`FOR UPDATE`) supaya dua permintaan bayar yang datang
    bersamaan tidak sama-sama lolos validasi lalu memotong stok dua kali.
    Di SQLite klausa ini diabaikan, tetapi alur tetap aman untuk demo karena
    satu penulis pada satu waktu; di MariaDB/MySQL lock benar-benar aktif.
    """
    ticket = Ticket.query.with_for_update().filter_by(id=ticket_id).first()
    if not ticket:
        raise ApiError("Tiket servis tidak ditemukan.", 404)
    if ticket.status == STATUS_SELESAI:
        raise ApiError("Tiket ini sudah dibayar.", 409)
    if ticket.status != STATUS_SELESAI_PENGERJAAN:
        raise ApiError("Tiket belum siap dibayar. Selesaikan pengerjaan terlebih dahulu.", 409)

    data = json_body()
    method = clean(data.get("method") or "tunai").lower()
    if method not in PAYMENT_METHODS:
        raise ApiError("Metode pembayaran harus 'tunai' atau 'qris'.", 400)

    pending = [i for i in ticket.items if i.approval_status == APPROVAL_PENDING]
    if pending:
        names = ", ".join(i.name for i in pending[:3])
        raise ApiError(
            f"Masih ada {len(pending)} item menunggu persetujuan pelanggan ({names}). "
            "Pastikan pelanggan menyetujui atau menolak item tersebut.",
            409,
        )

    # Validasi stok sebelum memotong (mencegah stok minus).
    needed: dict[int, int] = {}
    for item in ticket.items:
        if item.kind == "part" and item.part_id and item.approval_status == APPROVAL_APPROVED:
            needed[item.part_id] = needed.get(item.part_id, 0) + item.qty

    locked_parts = {}
    # Urutan penguncian selalu naik berdasarkan id. Tanpa ini, dua transaksi
    # yang memuat sparepart sama dalam urutan berbeda bisa saling menunggu
    # (deadlock) di MySQL.
    for part_id in sorted(needed):
        qty = needed[part_id]
        part = Part.query.with_for_update().filter_by(id=part_id).first()
        if not part:
            raise ApiError("Sparepart pada tiket sudah tidak tersedia.", 409)
        if part.stock < qty:
            raise ApiError(
                f"Stok {part.name} tidak cukup (tersisa {part.stock}, dibutuhkan {qty}).",
                409,
            )
        locked_parts[part_id] = (part, qty)

    # Potong stok (padanan trigger/stored procedure pada MariaDB).
    for part, qty in locked_parts.values():
        part.stock -= qty

    ticket.recalculate_total()
    ticket.status = STATUS_SELESAI
    ticket.payment_method = method
    ticket.paid_at = utcnow()
    ticket.invoice_number = f"INV-{now_wita().strftime('%y%m%d')}-{ticket.id:04d}"

    log_event(
        ticket,
        EVENT_PAID,
        f"Pembayaran {method.upper()} diterima. Nota {ticket.invoice_number} diterbitkan.",
        g.current_user,
    )

    db.session.commit()
    return jsonify(
        {
            "message": "Transaksi selesai. Stok barang sudah diperbarui.",
            "ticket": ticket.to_dict(detail=True),
        }
    )


# ------------------------------------------------------------------ Laporan
@bp.get("/dashboard")
@roles_required(ROLE_ADMIN)
def dashboard():
    """UC-15: rekap pendapatan harian/bulanan.

    Seluruh agregasi dilakukan di database (`SUM`, `COUNT`, `GROUP BY`), bukan
    dengan mengambil semua tiket ke memori Python. Dengan begitu biaya query
    tetap kecil meskipun riwayat transaksi sudah panjang.
    """
    period = clean(request.args.get("period") or "today").lower()
    _, end_day, start_utc, end_utc = _period_bounds(period)
    today = end_day

    paid_filter = (
        Ticket.status == STATUS_SELESAI,
        Ticket.paid_at.isnot(None),
        Ticket.paid_at >= start_utc,
        Ticket.paid_at < end_utc,
    )

    revenue_raw, ticket_count, vehicle_count = (
        db.session.query(
            db.func.coalesce(db.func.sum(Ticket.total_amount), 0),
            db.func.count(Ticket.id),
            db.func.count(db.distinct(Ticket.vehicle_id)),
        )
        .filter(*paid_filter)
        .one()
    )
    revenue = money(revenue_raw)
    ticket_count = int(ticket_count or 0)

    # Seri harian 7 hari terakhir: satu query, lalu bucket per tanggal WITA.
    series_start = today - timedelta(days=6)
    series_start_utc, series_end_utc = wita_range_utc(
        series_start, today + timedelta(days=1)
    )
    buckets = {
        (series_start + timedelta(days=offset)).isoformat(): 0
        for offset in range(7)
    }
    rows = (
        db.session.query(Ticket.paid_at, Ticket.total_amount)
        .filter(
            Ticket.status == STATUS_SELESAI,
            Ticket.paid_at.isnot(None),
            Ticket.paid_at >= series_start_utc,
            Ticket.paid_at < series_end_utc,
        )
        .all()
    )
    for paid_at, amount in rows:
        day = wita_day_of(paid_at)
        if day and day.isoformat() in buckets:
            buckets[day.isoformat()] += money(amount)
    series = [{"date": day, "total": total} for day, total in buckets.items()]

    # Sparepart/jasa terlaris: agregasi di SQL, bukan loop di Python.
    item_total = db.func.sum(TicketItem.unit_price * TicketItem.qty)
    top_rows = (
        db.session.query(
            TicketItem.name,
            db.func.sum(TicketItem.qty).label("qty"),
            item_total.label("total"),
        )
        .join(Ticket, TicketItem.ticket_id == Ticket.id)
        .filter(*paid_filter, TicketItem.approval_status == APPROVAL_APPROVED)
        .group_by(TicketItem.name)
        .order_by(item_total.desc())
        .limit(5)
        .all()
    )
    top_items = [
        {"name": name, "qty": int(qty or 0), "total": money(total or 0)}
        for name, qty, total in top_rows
    ]

    status_counts = {
        key: 0 for key in ("menunggu", "dikerjakan", "selesai_pengerjaan", "selesai")
    }
    for status, count in (
        db.session.query(Ticket.status, db.func.count(Ticket.id))
        .group_by(Ticket.status)
        .all()
    ):
        if status in status_counts:
            status_counts[status] = int(count)

    pending_approvals = TicketItem.query.filter_by(
        approval_status=APPROVAL_PENDING
    ).count()
    low_stock = Part.query.filter(
        Part.is_active.is_(True), Part.stock <= Part.min_stock
    ).count()

    recent = (
        ticket_query()
        .filter(*paid_filter)
        .order_by(Ticket.paid_at.desc())
        .limit(6)
        .all()
    )

    return jsonify(
        {
            "period": period,
            "stats": {
                "revenue": revenue,
                "tickets": ticket_count,
                "vehicles": int(vehicle_count or 0),
                "average": money(revenue / ticket_count) if ticket_count else 0,
                "pending_approvals": pending_approvals,
                "low_stock": low_stock,
                "status_counts": status_counts,
            },
            "series": series,
            "top_items": top_items,
            "recent": [t.to_dict() for t in recent],
        }
    )


@bp.get("/customers")
@roles_required(ROLE_ADMIN)
def list_customers():
    query = User.query.filter_by(role=ROLE_CUSTOMER).order_by(User.created_at.desc())
    customers, meta = paginate(query, default_limit=200)

    ids = [customer.id for customer in customers]
    ticket_stats: dict[int, dict] = {}
    vehicle_counts: dict[int, int] = {}
    if ids:
        for customer_id, count, spent in (
            db.session.query(
                Ticket.customer_id,
                db.func.count(Ticket.id),
                db.func.coalesce(
                    db.func.sum(
                        case(
                            (Ticket.status == STATUS_SELESAI, Ticket.total_amount),
                            else_=0,
                        )
                    ),
                    0,
                ),
            )
            .filter(Ticket.customer_id.in_(ids))
            .group_by(Ticket.customer_id)
            .all()
        ):
            ticket_stats[customer_id] = {"count": int(count), "spent": money(spent)}
        vehicle_counts = dict(
            db.session.query(Vehicle.user_id, db.func.count(Vehicle.id))
            .filter(Vehicle.user_id.in_(ids))
            .group_by(Vehicle.user_id)
            .all()
        )

    result = []
    for customer in customers:
        stats = ticket_stats.get(customer.id, {"count": 0, "spent": 0})
        result.append(
            {
                **customer.to_dict(include_contact=True),
                "vehicle_count": int(vehicle_counts.get(customer.id, 0)),
                "ticket_count": stats["count"],
                "total_spent": stats["spent"],
            }
        )
    return jsonify({"customers": result, "meta": meta})

# --------------------------------------------------- Ekspor laporan (CSV)
def _csv_cell(value) -> str:
    """Cegah CSV/formula injection saat file dibuka di Excel atau Sheets.

    Sel yang diawali =, +, -, @, tab, atau CR bisa dieksekusi sebagai formula.
    """
    text = "" if value is None else str(value)
    if text[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


@bp.get("/dashboard/export.csv")
@roles_required(ROLE_ADMIN)
def export_dashboard_csv():
    """RF-17 (tambahan): unduh rekap transaksi lunas sebagai CSV.

    Memakai koma sebagai pemisah dan penanda urutan (BOM) agar Excel
    membaca karakter Indonesia dengan benar.
    """
    import csv
    import io

    period = clean(request.args.get("period") or "today").lower()
    _, end_day, start_utc, end_utc = _period_bounds(period)

    tickets = (
        ticket_query(detail=True)
        .filter(
            Ticket.status == STATUS_SELESAI,
            Ticket.paid_at.isnot(None),
            Ticket.paid_at >= start_utc,
            Ticket.paid_at < end_utc,
        )
        .order_by(Ticket.paid_at.asc())
        .all()
    )

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "Nomor Nota",
            "Tanggal Bayar (WITA)",
            "Kode Tiket",
            "Pelanggan",
            "Kendaraan",
            "Mekanik",
            "Metode",
            "Jumlah Item",
            "Total (Rp)",
        ]
    )
    for t in tickets:
        writer.writerow(
            [
                _csv_cell(t.invoice_number or "-"),
                wita_datetime(t.paid_at or t.updated_at).strftime("%Y-%m-%d %H:%M"),
                _csv_cell(t.code),
                _csv_cell(t.customer.name if t.customer else "-"),
                _csv_cell(t.vehicle.plate_number if t.vehicle else "-"),
                _csv_cell(t.mechanic.name if t.mechanic else "-"),
                _csv_cell((t.payment_method or "-").upper()),
                len([i for i in t.items if i.approval_status == APPROVAL_APPROVED]),
                f"{money(t.total_amount):.0f}",
            ]
        )

    total = sum(money(t.total_amount) for t in tickets)
    writer.writerow([])
    writer.writerow(["TOTAL", "", "", "", "", "", "", len(tickets), f"{total:.0f}"])

    filename = f"laporan-bisa-{period}-{end_day.isoformat()}.csv"
    return Response(
        "\ufeff" + buffer.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
