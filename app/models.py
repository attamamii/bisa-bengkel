"""Model data BISA.

Skema dijaga tetap kompatibel dengan MariaDB/MySQL (sesuai SRS) sekaligus
bisa dijalankan di SQLite untuk pengembangan lokal.
"""

from datetime import datetime, timezone
from decimal import Decimal

from .extensions import db

# --- Peran pengguna -------------------------------------------------------
ROLE_CUSTOMER = "customer"
ROLE_MEKANIK = "mekanik"
ROLE_ADMIN = "admin"
ROLES = (ROLE_CUSTOMER, ROLE_MEKANIK, ROLE_ADMIN)

# --- Status tiket servis --------------------------------------------------
STATUS_MENUNGGU = "menunggu"
STATUS_DIKERJAKAN = "dikerjakan"
STATUS_SELESAI_PENGERJAAN = "selesai_pengerjaan"
STATUS_SELESAI = "selesai"
STATUS_DIBATALKAN = "dibatalkan"

STATUS_LABELS = {
    STATUS_MENUNGGU: "Menunggu",
    STATUS_DIKERJAKAN: "Dikerjakan",
    STATUS_SELESAI_PENGERJAAN: "Selesai Pengerjaan",
    STATUS_SELESAI: "Selesai",
    STATUS_DIBATALKAN: "Dibatalkan",
}

# --- Status persetujuan item ---------------------------------------------
APPROVAL_APPROVED = "approved"
APPROVAL_PENDING = "pending"
APPROVAL_REJECTED = "rejected"

ITEM_ESTIMASI = "estimasi"
ITEM_TAMBAHAN = "tambahan"

PAYMENT_METHODS = ("tunai", "qris", "midtrans")

# --- Status transaksi Midtrans (kolom payments.status) --------------------
# Nilai ternormalisasi dari `transaction_status` yang dikirim Midtrans;
# status mentah Midtrans selalu disimpan di payments.midtrans_status.
PAYMENT_PENDING = "pending"
PAYMENT_SETTLEMENT = "settlement"
PAYMENT_EXPIRE = "expire"
PAYMENT_CANCEL = "cancel"
PAYMENT_DENY = "deny"
PAYMENT_FAILURE = "failure"
PAYMENT_REFUND = "refund"
PAYMENT_CHALLENGE = "challenge"
PAYMENT_STATUSES = (
    PAYMENT_PENDING,
    PAYMENT_SETTLEMENT,
    PAYMENT_EXPIRE,
    PAYMENT_CANCEL,
    PAYMENT_DENY,
    PAYMENT_FAILURE,
    PAYMENT_REFUND,
    PAYMENT_CHALLENGE,
)
# Status yang dianggap "uang sudah masuk" sehingga tiket boleh dilunasi.
PAYMENT_PAID_STATUSES = (PAYMENT_SETTLEMENT,)

# --- Jenis peristiwa tiket (audit trail + notifikasi) ---------------------
EVENT_CREATED = "created"
EVENT_CLAIMED = "claimed"
EVENT_ITEM_REQUESTED = "item_requested"
EVENT_ITEM_APPROVED = "item_approved"
EVENT_ITEM_REJECTED = "item_rejected"
EVENT_FINISHED = "finished"
EVENT_PAID = "paid"
EVENT_PAYMENT_CREATED = "payment_created"
EVENT_PAYMENT_FAILED = "payment_failed"


def utcnow() -> datetime:
    """Waktu UTC naive agar konsisten di MariaDB maupun SQLite."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def money(value) -> int | float:
    """Konversi Decimal/None ke angka JSON.

    Rupiah tidak memakai pecahan, jadi nilai bulat dikirim sebagai integer
    (NFR-15). Nilai yang benar-benar memiliki sen tetap dikirim sebagai float
    agar tidak kehilangan informasi.
    """
    if value is None:
        return 0
    amount = value if isinstance(value, Decimal) else Decimal(str(value))
    if amount == amount.to_integral_value():
        return int(amount)
    return float(amount)


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(160), nullable=False, unique=True, index=True)
    phone = db.Column(db.String(24), nullable=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(16), nullable=False, default=ROLE_CUSTOMER, index=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    vehicles = db.relationship("Vehicle", back_populates="owner", cascade="all, delete-orphan")
    tickets = db.relationship(
        "Ticket",
        back_populates="customer",
        foreign_keys="Ticket.customer_id",
        cascade="all, delete-orphan",
    )
    analyses = db.relationship("AiAnalysis", back_populates="user", cascade="all, delete-orphan")

    @property
    def masked_phone(self) -> str:
        """Masking nomor telepon di layar mekanik (NFR-08)."""
        if not self.phone:
            return "-"
        digits = "".join(ch for ch in self.phone if ch.isdigit())
        if len(digits) < 8:
            return self.phone
        return f"{digits[:4]}-****-{digits[-4:]}"

    def to_dict(self, include_contact: bool = False) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "email": self.email,
            "phone": self.phone if include_contact else self.masked_phone,
            "role": self.role,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat(),
        }


class Vehicle(db.Model):
    __tablename__ = "vehicles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    plate_number = db.Column(db.String(16), nullable=False, index=True)
    brand = db.Column(db.String(60), nullable=True)
    model = db.Column(db.String(80), nullable=True)
    year = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    owner = db.relationship("User", back_populates="vehicles")
    tickets = db.relationship("Ticket", back_populates="vehicle")

    @property
    def label(self) -> str:
        detail = " ".join(part for part in (self.brand, self.model) if part)
        return f"{self.plate_number} · {detail}" if detail else self.plate_number

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "plate_number": self.plate_number,
            "brand": self.brand,
            "model": self.model,
            "year": self.year,
            "label": self.label,
        }


class Part(db.Model):
    """Master data sparepart (RF-11)."""

    __tablename__ = "parts"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(24), nullable=False, unique=True, index=True)
    name = db.Column(db.String(140), nullable=False)
    category = db.Column(db.String(60), nullable=False, default="Umum")
    unit = db.Column(db.String(20), nullable=False, default="pcs")
    price = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    stock = db.Column(db.Integer, nullable=False, default=0)
    min_stock = db.Column(db.Integer, nullable=False, default=3)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "code": self.code,
            "name": self.name,
            "category": self.category,
            "unit": self.unit,
            "price": money(self.price),
            "stock": self.stock,
            "min_stock": self.min_stock,
            "is_active": self.is_active,
            "low_stock": self.stock <= self.min_stock,
        }


class Service(db.Model):
    """Master data ongkos jasa.

    Tidak eksplisit ada di RF-11, namun dibutuhkan UC-05 (estimasi biaya
    mencakup sparepart + ongkos jasa).
    """

    __tablename__ = "services"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(24), nullable=False, unique=True, index=True)
    name = db.Column(db.String(140), nullable=False)
    category = db.Column(db.String(60), nullable=False, default="Umum")
    price = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "code": self.code,
            "name": self.name,
            "category": self.category,
            "price": money(self.price),
            "is_active": self.is_active,
        }


class Ticket(db.Model):
    __tablename__ = "tickets"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(24), nullable=False, unique=True, index=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    vehicle_id = db.Column(db.Integer, db.ForeignKey("vehicles.id"), nullable=False, index=True)
    mechanic_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)

    complaint = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(24), nullable=False, default=STATUS_MENUNGGU, index=True)
    estimate_min = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    estimate_max = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    total_amount = db.Column(db.Numeric(12, 2), nullable=False, default=0)

    payment_method = db.Column(db.String(16), nullable=True)
    paid_at = db.Column(db.DateTime, nullable=True, index=True)
    invoice_number = db.Column(db.String(32), nullable=True)

    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    __table_args__ = (
        # Laporan dan antrean hampir selalu memfilter status lalu mengurutkan
        # waktu. Composite index membuat query tersebut tetap cepat.
        db.Index("ix_tickets_status_created", "status", "created_at"),
        db.Index("ix_tickets_mechanic_status", "mechanic_id", "status"),
    )

    customer = db.relationship("User", back_populates="tickets", foreign_keys=[customer_id])
    mechanic = db.relationship("User", foreign_keys=[mechanic_id])
    vehicle = db.relationship("Vehicle", back_populates="tickets")
    items = db.relationship(
        "TicketItem",
        back_populates="ticket",
        cascade="all, delete-orphan",
        order_by="TicketItem.id",
    )
    events = db.relationship(
        "TicketEvent",
        back_populates="ticket",
        cascade="all, delete-orphan",
        order_by="TicketEvent.id",
    )
    payments = db.relationship(
        "Payment",
        back_populates="ticket",
        cascade="all, delete-orphan",
        order_by="Payment.id",
    )

    @property
    def latest_payment(self):
        """Transaksi pembayaran terakhir (biasanya Midtrans), atau None."""
        return self.payments[-1] if self.payments else None

    @property
    def pending_items(self):
        return [item for item in self.items if item.approval_status == APPROVAL_PENDING]

    @property
    def has_pending_approval(self) -> bool:
        return bool(self.pending_items)

    def recalculate_total(self) -> Decimal:
        """Total tagihan = item estimasi + item tambahan yang disetujui.

        Item yang masih menunggu persetujuan tidak dihitung agar pelanggan
        tidak melihat tagihan yang belum ia setujui (UC-07).
        """
        total = Decimal("0")
        for item in self.items:
            if item.approval_status != APPROVAL_APPROVED:
                continue
            total += Decimal(item.unit_price) * item.qty
        self.total_amount = total
        return total

    @property
    def pending_total(self) -> Decimal:
        return sum(
            (Decimal(item.unit_price) * item.qty for item in self.items
             if item.approval_status == APPROVAL_PENDING),
            Decimal("0"),
        )

    def to_dict(self, detail: bool = False) -> dict:
        data = {
            "id": self.id,
            "code": self.code,
            "status": self.status,
            "status_label": STATUS_LABELS.get(self.status, self.status),
            "complaint": self.complaint,
            "estimate_min": money(self.estimate_min),
            "estimate_max": money(self.estimate_max),
            "total_amount": money(self.total_amount),
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "vehicle": self.vehicle.to_dict() if self.vehicle else None,
            "customer": {
                "id": self.customer.id,
                "name": self.customer.name,
                "phone": self.customer.masked_phone,
            }
            if self.customer
            else None,
            "mechanic": {"id": self.mechanic.id, "name": self.mechanic.name}
            if self.mechanic
            else None,
            "pending_count": len(self.pending_items),
            "pending_total": money(self.pending_total),
            "payment_method": self.payment_method,
            "paid_at": self.paid_at.isoformat() if self.paid_at else None,
            "invoice_number": self.invoice_number,
            "payment_status": self.latest_payment.status if self.latest_payment else None,
        }
        if detail:
            data["items"] = [item.to_dict() for item in self.items]
            data["events"] = [event.to_dict() for event in self.events]
            data["payments"] = [payment.to_dict() for payment in self.payments]
        return data

class Payment(db.Model):
    """Satu percobaan pembayaran online (Midtrans Snap) untuk sebuah tiket.

    Tabel terpisah — bukan kolom baru di `tickets` — supaya basis data lama
    yang sudah terisi tetap bekerja: `db.create_all()` cukup membuat tabel
    baru ini tanpa ALTER TABLE. Satu tiket bisa punya banyak Payment karena
    transaksi yang kedaluwarsa/dibatalkan di Midtrans perlu dibuat ulang
    dengan `order_id` baru; kolom `tickets.payment_method/paid_at/
    invoice_number` tetap menjadi sumber kebenaran setelah lunas.
    """

    __tablename__ = "payments"

    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.Integer, db.ForeignKey("tickets.id"), nullable=False, index=True)
    # order_id yang dikirim ke Midtrans (unik per percobaan), maks. 50 karakter.
    order_id = db.Column(db.String(64), nullable=False, unique=True, index=True)
    snap_token = db.Column(db.String(128), nullable=True)
    redirect_url = db.Column(db.Text, nullable=True)
    transaction_id = db.Column(db.String(64), nullable=True, index=True)
    payment_type = db.Column(db.String(32), nullable=True)  # qris, va_bca, credit_card, ...
    status = db.Column(db.String(24), nullable=False, default=PAYMENT_PENDING, index=True)
    midtrans_status = db.Column(db.String(32), nullable=True)
    gross_amount = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    raw_response = db.Column(db.Text, nullable=False, default="{}")  # JSON notifikasi terakhir
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    paid_at = db.Column(db.DateTime, nullable=True)

    ticket = db.relationship("Ticket", back_populates="payments")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "ticket_id": self.ticket_id,
            "order_id": self.order_id,
            "snap_token": self.snap_token,
            "redirect_url": self.redirect_url,
            "transaction_id": self.transaction_id,
            "payment_type": self.payment_type,
            "status": self.status,
            "midtrans_status": self.midtrans_status,
            "gross_amount": money(self.gross_amount),
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "paid_at": self.paid_at.isoformat() if self.paid_at else None,
        }


class TicketEvent(db.Model):
    """Jejak audit setiap perubahan penting pada tiket servis.

    Dipakai untuk dua hal:
    1. Timeline transparansi pada detail tiket (materi tambahan UC-06..UC-13).
    2. Sumber notifikasi near-real-time (RF-09) — klien melakukan polling
       memakai `id` terakhir yang sudah dilihat sebagai kursor.
    """

    __tablename__ = "ticket_events"

    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.Integer, db.ForeignKey("tickets.id"), nullable=False, index=True)
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    kind = db.Column(db.String(24), nullable=False, index=True)
    message = db.Column(db.String(255), nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    ticket = db.relationship("Ticket", back_populates="events")
    actor = db.relationship("User")

    __table_args__ = (
        db.Index("ix_ticket_events_ticket_id_id", "ticket_id", "id"),
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "ticket_id": self.ticket_id,
            "ticket_code": self.ticket.code if self.ticket else None,
            "kind": self.kind,
            "message": self.message,
            "actor": self.actor.name if self.actor else "Sistem",
            "created_at": self.created_at.isoformat(),
        }

def log_event(ticket: Ticket, kind: str, message: str, actor=None) -> TicketEvent:
    """Catat peristiwa tiket. Pemanggil bertanggung jawab atas commit."""
    event = TicketEvent(
        ticket_id=ticket.id,
        actor_id=getattr(actor, "id", None),
        kind=kind,
        message=message,
    )
    db.session.add(event)
    return event


class TicketItem(db.Model):
    __tablename__ = "ticket_items"

    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.Integer, db.ForeignKey("tickets.id"), nullable=False, index=True)
    kind = db.Column(db.String(12), nullable=False, default="part")  # part | service
    part_id = db.Column(db.Integer, db.ForeignKey("parts.id"), nullable=True)
    service_id = db.Column(db.Integer, db.ForeignKey("services.id"), nullable=True)
    name = db.Column(db.String(160), nullable=False)
    qty = db.Column(db.Integer, nullable=False, default=1)
    unit_price = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    source = db.Column(db.String(12), nullable=False, default=ITEM_ESTIMASI)
    approval_status = db.Column(
        db.String(12), nullable=False, default=APPROVAL_APPROVED, index=True
    )
    reason = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    ticket = db.relationship("Ticket", back_populates="items")
    part = db.relationship("Part")

    __table_args__ = (
        db.Index("ix_ticket_items_ticket_approval", "ticket_id", "approval_status"),
    )

    @property
    def subtotal(self) -> Decimal:
        return Decimal(self.unit_price) * self.qty

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "name": self.name,
            "qty": self.qty,
            "unit_price": money(self.unit_price),
            "subtotal": money(self.subtotal),
            "source": self.source,
            "approval_status": self.approval_status,
            "reason": self.reason,
            "part_id": self.part_id,
            "service_id": self.service_id,
        }


class AiAnalysis(db.Model):
    """Riwayat analisis keluhan (padanan 'history chat' pada TOC)."""

    __tablename__ = "ai_analyses"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    vehicle_id = db.Column(db.Integer, db.ForeignKey("vehicles.id"), nullable=True)
    complaint = db.Column(db.Text, nullable=False)
    summary = db.Column(db.String(255), nullable=False, default="")
    estimate_min = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    estimate_max = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    payload = db.Column(db.Text, nullable=False, default="{}")  # JSON hasil analisis
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    user = db.relationship("User", back_populates="analyses")

    __table_args__ = (
        db.Index("ix_ai_analyses_user_created", "user_id", "created_at"),
    )

    def to_dict(self) -> dict:
        import json

        return {
            "id": self.id,
            "complaint": self.complaint,
            "summary": self.summary,
            "estimate_min": money(self.estimate_min),
            "estimate_max": money(self.estimate_max),
            "created_at": self.created_at.isoformat(),
            "vehicle_id": self.vehicle_id,
            "result": json.loads(self.payload or "{}"),
        }


class RevokedToken(db.Model):
    """Daftar token yang sudah dicabut (logout / ganti kata sandi).

    JWT bersifat stateless, sehingga butuh daftar hitam agar token yang sudah
    logout tidak bisa dipakai ulang sampai masa berlakunya habis.
    """

    __tablename__ = "revoked_tokens"

    id = db.Column(db.Integer, primary_key=True)
    jti = db.Column(db.String(64), nullable=False, unique=True, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    reason = db.Column(db.String(40), nullable=False, default="logout")
    expires_at = db.Column(db.DateTime, nullable=False, index=True)
    revoked_at = db.Column(db.DateTime, nullable=False, default=utcnow)
