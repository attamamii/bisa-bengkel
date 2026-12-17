"""Uji integrasi pembayaran Midtrans Snap (RF-13).

Jalankan dari folder mana pun:
    python tests/midtrans_check.py

Modes:
- Default MIDTRANS_MOCK=1: transaksi dibuat lokal (tanpa jaringan), webhook
  ditandatangani dengan SHA-512 yang dihitung independen di skrip ini.
- Satu kasus mem-patch `urlopen` untuk memverifikasi payload & header
  Basic Auth yang dikirim ke API Snap yang sesungguhnya.
"""

import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

MIDTRANS_DB = Path(__file__).resolve().parent / ".midtrans.db"
if MIDTRANS_DB.exists():
    MIDTRANS_DB.unlink()

SERVER_KEY = "SB-Server-Key-test-bisa-1234567890"
os.environ["DB_ENGINE"] = "sqlite"
os.environ["DATABASE_URL"] = f"sqlite:///{MIDTRANS_DB.as_posix()}"
os.environ["AUTO_SEED"] = "true"
os.environ["MIDTRANS_MOCK"] = "1"
os.environ["MIDTRANS_SERVER_KEY"] = SERVER_KEY
os.environ["MIDTRANS_CLIENT_KEY"] = "SB-Midtrans-Client-Key-test-1234567890"
os.environ["MIDTRANS_IS_PRODUCTION"] = "0"

from app import create_app  # noqa: E402
from app import payments as midtrans  # noqa: E402
from app.extensions import db as _db  # noqa: E402

app = create_app()
app.config["TESTING"] = True
client = app.test_client()

failures = []


def call(method, path, token=None, **kw):
    headers = kw.pop("headers", {})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    resp = getattr(client, method)(path, headers=headers, **kw)
    try:
        body = resp.get_json()
    except Exception:
        body = resp.data[:200]
    return resp.status_code, body


def login(email, password):
    code, body = call("post", "/api/auth/login", json={"email": email, "password": password})
    assert code == 200, (email, code, body)
    return body["token"]


def check(name, condition, detail=""):
    print(("PASS " if condition else "FAIL ") + name + ("" if condition else f" -> {detail}"))
    if not condition:
        failures.append(name)


def sign(order_id, status_code, gross_amount, key=SERVER_KEY):
    """SHA512 independen — sengaja tidak memakai helper aplikasi."""
    raw = f"{order_id}{status_code}{gross_amount}{key}".encode("utf-8")
    return hashlib.sha512(raw).hexdigest()


def notify(order_id, gross, trx_status, signature=None, payment_type="qris", fraud_status=None):
    gross_text = f"{gross:.2f}" if not isinstance(gross, str) else gross
    body = {
        "order_id": order_id,
        "status_code": "200",
        "gross_amount": gross_text,
        "transaction_status": trx_status,
        "payment_type": payment_type,
        "transaction_id": f"tx-{order_id}",
        "signature_key": signature if signature is not None else sign(order_id, "200", gross_text),
    }
    if fraud_status is not None:
        body["fraud_status"] = fraud_status
    return call("post", "/api/payments/midtrans/notification", json=body)


admin = login("admin@bisa.id", "Admin#123")
mekanik = login("andi@bisa.id", "Mekanik#123")
customer = login("budi@bisa.id", "Customer#123")
code, body = call("get", "/api/customer/vehicles", customer)
vehicle_id = body["vehicles"][0]["id"]


def make_finished_ticket():
    code_a, body_a = call(
        "post", "/api/customer/analyze", customer,
        json={"complaint": "Rem depan bunyi berdecit dan pedal blong", "vehicle_id": vehicle_id},
    )
    assert code_a == 200, body_a
    code_t, body_t = call(
        "post", "/api/tickets", customer,
        json={"vehicle_id": vehicle_id, "complaint": body_a["result"]["complaint"],
              "items": body_a["result"]["items"]},
    )
    assert code_t == 201, body_t
    tid = body_t["ticket"]["id"]
    code_c, body_c = call("post", f"/api/workshop/tickets/{tid}/claim", mekanik)
    assert code_c == 200, body_c
    code_f, body_f = call("post", f"/api/workshop/tickets/{tid}/finish", mekanik)
    assert code_f == 200, body_f
    return tid


def part_stock(part_id_or_name):
    code_p, body_p = call("get", f"/api/admin/parts?q={part_id_or_name}", admin)
    assert code_p == 200 and body_p["parts"], body_p
    return body_p["parts"][0]["stock"]


# ---------------------------------------------------------------- config
code, body = call("get", "/api/payments/midtrans/config")
check("config Midtrans publik", code == 200 and body["midtrans"]["configured"]
      and body["midtrans"]["mock"] and body["midtrans"]["client_key"]
      and body["midtrans"]["snap_js_url"] == "", body)

with app.app_context():
    expected = sign("ORDER-1", "200", "150000.00")
    check("signature = SHA512(order+code+gross+server_key)",
          midtrans.compute_signature("ORDER-1", "200", "150000.00") == expected)
    check("URL status/expire/capture memakai host Core API api.sandbox, bukan Snap app.sandbox",
          midtrans._status_api_url("X").startswith("https://api.sandbox.midtrans.com/v2/X/status")
          and midtrans._expire_api_url("X").startswith("https://api.sandbox.midtrans.com/v2/X/expire")
          and midtrans._capture_api_url() == "https://api.sandbox.midtrans.com/v2/capture"
          and midtrans._snap_api_url().startswith("https://app.sandbox.midtrans.com/snap/v1/transactions"),
          (midtrans._status_api_url("X"), midtrans._expire_api_url("X"), midtrans._snap_api_url()))

    # Hanya Server Key terisi (Client Key kosong): transaksi tetap bisa
    # dibuat; popup nonaktif dan frontend memakai redirect_url.
    saved_client_key = app.config.get("MIDTRANS_CLIENT_KEY")
    saved_mock = app.config.get("MIDTRANS_MOCK")
    app.config["MIDTRANS_MOCK"] = False
    app.config["MIDTRANS_CLIENT_KEY"] = ""
    cfg = midtrans.public_config()
    check("server key saja sudah configured (client key opsional)",
          cfg["configured"] and not cfg["client_key"] and not cfg["snap_js_url"], cfg)
    app.config["MIDTRANS_CLIENT_KEY"] = saved_client_key
    app.config["MIDTRANS_MOCK"] = saved_mock

# ---------------------------------------------------------------- alur utama
ticket_id = make_finished_ticket()
code, body = call("get", f"/api/tickets/{ticket_id}", customer)
part_item = next(i for i in body["ticket"]["items"] if i["kind"] == "part")
stock_before = part_stock(part_item["name"])

code, body = call("post", f"/api/tickets/{ticket_id}/payment/midtrans", customer)
check("buat transaksi Midtrans", code == 201 and body["payment"]["status"] == "pending"
      and body["payment"]["order_id"].startswith("BISA-")
      and body["payment"]["snap_token"], body)
order_id = body["payment"]["order_id"] if code == 201 else ""
gross = body["payment"]["gross_amount"] if code == 201 else 0

code, body = call("post", f"/api/tickets/{ticket_id}/payment/midtrans", customer)
check("klik bayar ulang memakai transaksi pending yang sama",
      code == 201 and body["payment"]["order_id"] == order_id, body)

code, _ = call("post", f"/api/tickets/{ticket_id}/payment/midtrans", mekanik)
check("mekanik ditolak membuat pembayaran", code == 403, code)

import time
other_email = f"lain-{int(time.time())}@bisa.id"
code, _ = call("post", "/api/auth/register", json={
    "name": "Pelanggan Lain", "email": other_email, "password": "Customer#456"})
if code == 201:
    other_token = login(other_email, "Customer#456")
    code_o, _ = call("post", f"/api/tickets/{ticket_id}/payment/midtrans", other_token)
    check("customer lain ditolak membayar tiket orang", code_o == 403, code_o)
else:
    check("registrasi customer lain untuk uji 403", False, code)

code, _ = notify(order_id, gross, "settlement", signature=sign(order_id, "200", f"{gross:.2f}", key="salah"))
check("webhook signature salah ditolak 403", code == 403, code)
code, body = call("get", f"/api/tickets/{ticket_id}", customer)
check("ticket tetap belum lunas setelah webhook palsu", body["ticket"]["status"] == "selesai_pengerjaan", body)

code, _ = notify(order_id, gross + 1000, "settlement")
check("webhook nominal tidak cocok ditolak 400", code == 400, code)

code, body = notify(order_id, gross, "expire")
check("webhook expire diterima", code == 200 and body["transaction_status"] == "expire", body)
code, body = call("get", f"/api/tickets/{ticket_id}/payment", customer)
check("ticket masih bisa dibayar setelah expire",
      body["payment"]["status"] == "expire" and body["ticket"]["status"] == "selesai_pengerjaan", body)

code, body = call("post", f"/api/tickets/{ticket_id}/payment/midtrans", customer)
new_order = body["payment"]["order_id"] if code == 201 else ""
check("transaksi baru dibuat setelah expire (order_id baru)",
      code == 201 and new_order != order_id and new_order, body)
order_id = new_order

code, body = notify(order_id, gross, "settlement")
check("webhook settlement valid diterima", code == 200 and body["transaction_status"] == "settlement", body)

code, body = call("get", f"/api/tickets/{ticket_id}", customer)
check("setelah settlement: tiket LUNAS (status selesai, timeline tercentang) + nota terbit",
      body["ticket"]["status"] == "selesai" and body["ticket"]["payment_method"] == "midtrans"
      and body["ticket"]["invoice_number"], body)

stock_after = part_stock(part_item["name"])
expected_stock = stock_before - part_item["qty"]
check("stok terpotong tepat sekali", stock_after == expected_stock, (stock_before, stock_after, part_item["qty"]))

code, _ = notify(order_id, gross, "settlement")
stock_repeat = part_stock(part_item["name"])
check("webhook settlement berulang idempoten (tanpa potong stok kedua)",
      code == 200 and stock_repeat == stock_after, (code, stock_repeat))

code, body = call("get", f"/api/tickets/{ticket_id}/nota", customer)
check("nota dapat dibuka customer", code == 200 and body["nota"]["payment_method"] == "midtrans", body)

code, _ = call("post", f"/api/tickets/{ticket_id}/payment/midtrans", customer)
check("bayar tiket yang sudah lunas ditolak 409", code == 409, code)

# ---------------------------------------------------------------- kasir admin
ticket2 = make_finished_ticket()
code, body = call("post", f"/api/admin/cashier/{ticket2}/pay", admin, json={"method": "midtrans"})
check("kasir membuat transaksi Midtrans (belum lunas)",
      code == 201 and body["payment"]["status"] == "pending"
      and body["ticket"]["status"] == "selesai_pengerjaan", body)

code, body = call("post", f"/api/tickets/{ticket2}/payment/midtrans/mock-settle", customer)
check("mock-settle melunasi pada mode simulasi",
      code == 200 and body["ticket"]["status"] == "selesai"
      and body["ticket"]["payment_method"] == "midtrans", body)

# ---------------------------------------------------------------- regresi tunai
ticket3 = make_finished_ticket()
code, body = call("post", f"/api/admin/cashier/{ticket3}/pay", admin, json={"method": "tunai"})
check("bayar tunai kasir tetap bekerja", code == 200 and body["ticket"]["status"] == "selesai", body)

code, body = call(
    "post", "/api/customer/analyze", customer,
    json={"complaint": "Rem depan bunyi berdecit dan pedal blong", "vehicle_id": vehicle_id})
code, body_t = call(
    "post", "/api/tickets", customer,
    json={"vehicle_id": vehicle_id, "complaint": body["result"]["complaint"],
          "items": body["result"]["items"]})
code, _ = call("post", f"/api/tickets/{body_t['ticket']['id']}/payment/midtrans", customer)
check("bayar tiket yang belum selesai pengerjaan ditolak 409", code == 409, code)

# ---------------------------------------------------------------- ganti metode
ticket5 = make_finished_ticket()
code, body = call("post", f"/api/tickets/{ticket5}/payment/midtrans", customer)
old_order = body["payment"]["order_id"] if code == 201 else ""
check("transaksi awal dibuat untuk skenario ganti metode", code == 201 and old_order, body)

code, _ = call("post", f"/api/tickets/{ticket5}/payment/midtrans/cancel", mekanik)
check("mekanik ditolak membatalkan pembayaran", code == 403, code)

code, body = call("post", f"/api/tickets/{ticket5}/payment/midtrans/cancel", customer)
check("transaksi pending dibatalkan (ganti metode)",
      code == 200 and body["payment"]["order_id"] == old_order
      and body["payment"]["status"] == "cancel", body)

code, body = call("get", f"/api/tickets/{ticket5}", customer)
check("tiket belum lunas & masih bisa dibayar dengan metode lain",
      body["ticket"]["status"] == "selesai_pengerjaan"
      and body["ticket"]["payment_status"] == "cancel", body)

code, _ = call("post", f"/api/tickets/{ticket5}/payment/midtrans/cancel", customer)
check("membatalkan dua kali tanpa transaksi pending ditolak 409", code == 409, code)

code, body = call("post", f"/api/tickets/{ticket5}/payment/midtrans", customer)
check("transaksi baru dibuat setelah batal (order_id baru)",
      code == 201 and body["payment"]["order_id"] != old_order
      and body["payment"]["status"] == "pending", body)

# ---------------------------------------------------------------- kartu kredit
ticket6 = make_finished_ticket()
code, body = call("post", f"/api/tickets/{ticket6}/payment/midtrans", customer)
order6 = body["payment"]["order_id"] if code == 201 else ""
gross6 = body["payment"]["gross_amount"] if code == 201 else 0

code, body = notify(order6, gross6, "authorize", payment_type="credit_card", fraud_status="accept")
check("kartu authorize belum melunasi (masih pending, dana baru diblokir bank)",
      code == 200 and body["transaction_status"] == "pending", body)

code, body = notify(order6, gross6, "capture", payment_type="credit_card", fraud_status="accept")
check("kartu capture+fraud accept melunasi tiket",
      code == 200 and body["transaction_status"] == "settlement", body)
code, body = call("get", f"/api/tickets/{ticket6}", customer)
check("tiket kartu kredit berstatus selesai + metode midtrans",
      body["ticket"]["status"] == "selesai" and body["ticket"]["payment_method"] == "midtrans", body)

ticket7 = make_finished_ticket()
code, body = call("post", f"/api/tickets/{ticket7}/payment/midtrans", customer)
order7 = body["payment"]["order_id"] if code == 201 else ""
gross7 = body["payment"]["gross_amount"] if code == 201 else 0
code, body = notify(order7, gross7, "capture", payment_type="credit_card", fraud_status="challenge")
code, body = call("get", f"/api/tickets/{ticket7}", customer)
check("kartu capture+fraud challenge TIDAK melunasi (ditinjau FDS)",
      body["ticket"]["status"] == "selesai_pengerjaan"
      and body["ticket"]["payment_status"] == "challenge", body)

# ---------------------------------------------------------------- mock nonaktif
app.config["MIDTRANS_MOCK"] = False
ticket4 = make_finished_ticket()
code, _ = call("post", f"/api/tickets/{ticket4}/payment/midtrans/mock-settle", customer)
check("mock-settle menolak saat mode simulasi mati", code == 404, code)
app.config["MIDTRANS_MOCK"] = True

# ---------------------------------------------------------------- payload Snap nyata (urlopen di-patch)
app.config["MIDTRANS_MOCK"] = False
captured = {}


class FakeResponse:
    def read(self):
        return json.dumps({
            "token": "snap-token-asli-123",
            "redirect_url": "https://app.sandbox.midtrans.com/snap/v2/transactions/snap-token-asli-123",
        }).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def fake_urlopen(request, timeout=None):
    captured["url"] = request.full_url
    captured["auth"] = request.get_header("Authorization")
    captured["payload"] = json.loads(request.data.decode("utf-8"))
    return FakeResponse()


original_urlopen = midtrans.urllib.request.urlopen
midtrans.urllib.request.urlopen = fake_urlopen
try:
    code, body = call("post", f"/api/tickets/{ticket4}/payment/midtrans", customer)
finally:
    midtrans.urllib.request.urlopen = original_urlopen
app.config["MIDTRANS_MOCK"] = True

import base64 as _b64
expected_auth = "Basic " + _b64.b64encode(f"{SERVER_KEY}:".encode()).decode()
check("payload Snap asli: token diterima", code == 201 and body["payment"]["snap_token"] == "snap-token-asli-123", body)
check("payload Snap asli: URL sandbox + Basic Auth server key",
      captured.get("url", "").startswith("https://app.sandbox.midtrans.com/snap/v1/transactions")
      and captured.get("auth") == expected_auth, captured)
payload = captured.get("payload", {})
check("payload Snap asli: gross_amount = total tiket & item_details cocok",
      payload.get("transaction_details", {}).get("gross_amount") == body["payment"]["gross_amount"]
      and sum(i["price"] * i["quantity"] for i in payload.get("item_details", []))
          == body["payment"]["gross_amount"], payload)
check("payload Snap asli: callback finish ke detail tiket",
      payload.get("callbacks", {}).get("finish", "").endswith(f"#/customer/tiket/{ticket4}"), payload)
check("payload Snap asli: hanya Virtual Account yang diaktifkan",
      payload.get("enabled_payments") == [
          "bca_va", "bni_va", "bri_va", "echannel", "permata_va", "cimb_va",
      ], payload)

# ---------------------------------------------------------------- authorize -> Capture API (di-patch)
ticket8 = make_finished_ticket()
code, body = call("post", f"/api/tickets/{ticket8}/payment/midtrans", customer)
order8 = body["payment"]["order_id"] if code == 201 else ""
gross8 = body["payment"]["gross_amount"] if code == 201 else 0

capture_calls = []
original_capture = midtrans.capture_transaction


def fake_capture(transaction_id, gross_amount):
    capture_calls.append((transaction_id, gross_amount))
    return {
        "status_code": "200",
        "transaction_id": transaction_id,
        "order_id": order8,
        "payment_type": "credit_card",
        "transaction_status": "capture",
        "fraud_status": "accept",
        "gross_amount": f"{gross8:.2f}",
    }


app.config["MIDTRANS_MOCK"] = False
midtrans.capture_transaction = fake_capture
try:
    code, body = notify(order8, gross8, "authorize", payment_type="credit_card", fraud_status="accept")
finally:
    midtrans.capture_transaction = original_capture
    app.config["MIDTRANS_MOCK"] = True

check("authorize memicu Capture API dengan transaction_id & nominal yang benar",
      capture_calls == [(f"tx-{order8}", gross8)], capture_calls)
code, body = call("get", f"/api/tickets/{ticket8}", customer)
check("authorize yang berhasil di-capture melunasi tiket",
      body["ticket"]["status"] == "selesai", body)

# ---------------------------------------------------------------- sync-pending latar belakang
ticket9 = make_finished_ticket()
code, body = call("post", f"/api/tickets/{ticket9}/payment/midtrans", customer)
order9 = body["payment"]["order_id"] if code == 201 else ""

original_fetch = midtrans.fetch_transaction_status


def fake_fetch_settled(order_id):
    payment = midtrans.Payment.query.filter_by(order_id=order_id).first()
    gross_text = f"{payment.gross_amount:.2f}" if payment else "305000.00"
    return {
        "order_id": order_id,
        "status_code": "200",
        "gross_amount": gross_text,
        "transaction_status": "settlement",
        "payment_type": "qris",
        "transaction_id": f"tx-{order_id}",
        "signature_key": sign(order_id, "200", gross_text),
    }


app.config["MIDTRANS_MOCK"] = False
midtrans.fetch_transaction_status = fake_fetch_settled
try:
    code, body = call("post", "/api/payments/sync-pending", customer)
finally:
    midtrans.fetch_transaction_status = original_fetch
    app.config["MIDTRANS_MOCK"] = True

mine = [r for r in body.get("results", []) if r.get("ticket_id") == ticket9] if isinstance(body, dict) else []
check("sync-pending melunasi tiket yang dibayar di tab Midtrans",
      code == 200 and mine and mine[0]["ticket_status"] == "selesai", body)

# ---------------------------------------------------------------- endpoint cek status (?sync=1)
ticket_sync = make_finished_ticket()
code, body = call("post", f"/api/tickets/{ticket_sync}/payment/midtrans", customer)
order_sync = body["payment"]["order_id"] if code == 201 else ""
sync_calls = []


def fake_fetch_sync_va(order_id):
    sync_calls.append(order_id)
    payment = midtrans.Payment.query.filter_by(order_id=order_id).first()
    gross_text = f"{payment.gross_amount:.2f}" if payment else "305000.00"
    return {
        "order_id": order_id,
        "status_code": "200",
        "gross_amount": gross_text,
        "transaction_status": "settlement",
        "payment_type": "bca_va",
        "transaction_id": f"tx-{order_id}",
        "signature_key": sign(order_id, "200", gross_text),
    }


app.config["MIDTRANS_MOCK"] = False
midtrans.fetch_transaction_status = fake_fetch_sync_va
try:
    code, body = call(
        "get", f"/api/tickets/{ticket_sync}/payment?sync=1&order_id={order_sync}", customer
    )
finally:
    midtrans.fetch_transaction_status = original_fetch
    app.config["MIDTRANS_MOCK"] = True
check("GET ?sync=1&order_id=... memanggil Status API, update DB, dan mengembalikan status lunas",
      code == 200 and sync_calls == [order_sync]
      and body["ticket"]["status"] == "selesai"
      and body["payment"]["status"] == "settlement", body)

ticket10 = make_finished_ticket()
code, body = call("post", f"/api/tickets/{ticket10}/payment/midtrans", customer)
app.config["MIDTRANS_MOCK"] = False
midtrans.fetch_transaction_status = lambda order_id: {"status_code": "404", "status_message": "not found"}
try:
    code, body = call("post", "/api/payments/sync-pending", customer)
finally:
    midtrans.fetch_transaction_status = original_fetch
    app.config["MIDTRANS_MOCK"] = True

mine = [r for r in body.get("results", []) if r.get("ticket_id") == ticket10] if isinstance(body, dict) else []
check("sync-pending bertahan saat Midtrans membalas 404 (transaksi Snap belum terdaftar)",
      code == 200 and mine and mine[0]["payment_status"] == "pending", body)

# ---------------------------------------------------------------- self-heal tiket lama
# Kasus tiket lama: baris Payment sudah `settlement` tetapi tiket belum
# difinalisasi. ?sync=1 harus tetap melunasi tiket (LUNAS) tanpa transaksi baru.
ticket_heal = make_finished_ticket()
code, body = call("post", f"/api/tickets/{ticket_heal}/payment/midtrans", customer)
order_heal = body["payment"]["order_id"] if code == 201 else ""
with app.app_context():
    old_payment = midtrans.Payment.query.filter_by(order_id=order_heal).first()
    old_payment.status = "settlement"
    old_payment.midtrans_status = "settlement"
    old_payment.payment_type = "bca_va"
    _db.session.commit()
code, body = call(
    "get", f"/api/tickets/{ticket_heal}/payment?sync=1&order_id={order_heal}", customer
)
check("self-heal: payment settlement lama -> ?sync=1 melunasi tiket (LUNAS)",
      code == 200 and body["ticket"]["status"] == "selesai"
      and body["payment"]["status"] == "settlement"
      and body["ticket"]["invoice_number"], body)

print()
print("FAILURES:", failures if failures else "none")
sys.exit(1 if failures else 0)
