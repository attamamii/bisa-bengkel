"""Bukti eksekusi 30 test case pada TEST_CASE.md.

10 fitur x 3 kategori (normal / anomaly / blocker) = 30 kasus.

Jalankan dari folder mana pun:
    python tests/testcase_10_fitur.py

Memakai SQLite terpisah di tests/, jadi bisa.db tidak tersentuh.
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
DB = Path(__file__).resolve().parent / ".testcase.db"
if DB.exists():
    DB.unlink()

os.environ["DB_ENGINE"] = "sqlite"
os.environ["DATABASE_URL"] = "sqlite:///" + DB.as_posix()
os.environ["AUTO_SEED"] = "true"

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import User  # noqa: E402

app = create_app()
app.config["TESTING"] = True
client = app.test_client()

results = []
_ip = [100]


def next_ip():
    _ip[0] += 1
    return f"10.7.{_ip[0] // 250}.{_ip[0] % 250}"


def call(method, path, token=None, **kw):
    headers = kw.pop("headers", {})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    resp = getattr(client, method)(path, headers=headers,
                                   environ_base={"REMOTE_ADDR": next_ip()}, **kw)
    try:
        body = resp.get_json()
    except Exception:
        body = resp.data[:300].decode("utf-8", "replace")
    return resp.status_code, body, resp


def chk(fitur, kind, name, cond, detail=""):
    print(f"{'PASS' if cond else 'FAIL'} {fitur} [{kind}] {name}"
          + ("" if cond else f"  -> {detail}"))
    results.append((fitur, kind, name, bool(cond)))


def login(email, password):
    code, body, _ = call("post", "/api/auth/login",
                         json={"email": email, "password": password})
    assert code == 200, (email, code, body)
    return body["token"]


# ------------------------------------------------------------------ setup
admin = login("admin@bisa.id", "Admin#123")
mekanik = login("andi@bisa.id", "Mekanik#123")
customer = login("budi@bisa.id", "Customer#123")

code, body, _ = call("get", "/api/customer/vehicles", customer)
vehicle_id = body["vehicles"][0]["id"]

code, body, _ = call("post", "/api/admin/parts", admin, json={
    "code": "TC-A", "name": "Part Uji TC A", "category": "Uji", "unit": "pcs",
    "price": 50000, "stock": 5, "min_stock": 1,
})
part_a = body["part"]["id"]
code, body, _ = call("post", "/api/admin/parts", admin, json={
    "code": "TC-B", "name": "Part Uji TC B", "category": "Uji", "unit": "pcs",
    "price": 20000, "stock": 1, "min_stock": 1,
})
part_b = body["part"]["id"]
code, body, _ = call("get", "/api/workshop/catalog/services", mekanik)
service_id = body["services"][0]["id"]

code, body, _ = call("post", "/api/admin/mechanics", admin, json={
    "name": "Mekanik Uji TC", "email": "tcmek2@bisa.id", "password": "Mekanik#123",
})
mekanik2 = login("tcmek2@bisa.id", "Mekanik#123")

# ================================================================ FITUR 1
# Registrasi Pengguna
code, body, _ = call("post", "/api/auth/register", json={
    "name": "Customer TC", "email": "tc@bisa.id", "password": "Rahasia#123",
    "phone": "081234567890",
})
fresh = login("tc@bisa.id", "Rahasia#123") if code == 201 else None
chk("F1 Registrasi", "normal",
    "daftar data lengkap -> 201 dan akun bisa langsung login",
    code == 201 and fresh is not None, (code, body))

code, body, _ = call("post", "/api/auth/register", json={
    "name": "Customer TC", "email": "tc@bisa.id", "password": "Rahasia#123",
    "phone": "081234567890",
})
chk("F1 Registrasi", "anomaly", "daftar pakai email yang sudah terdaftar -> 409",
    code == 409, (code, body))

with app.app_context():
    row = User.query.filter_by(email="tc@bisa.id").first()
    pwd = row.password_hash if row else ""
chk("F1 Registrasi", "blocker", "password tersimpan sebagai hash bcrypt, bukan plaintext",
    pwd.startswith("$2b$") and "Rahasia#123" not in pwd, pwd[:20])

customer2 = fresh

# ================================================================ FITUR 2
# Login, Logout & Otorisasi Peran
roles = []
for token, want in ((admin, "admin"), (mekanik, "mekanik"), (customer, "customer")):
    code, body, _ = call("get", "/api/auth/me", token)
    roles.append(code == 200 and body["user"]["role"] == want)
chk("F2 Login", "normal",
    "login admin/mekanik/customer -> 200 + token sesuai role", all(roles), roles)

code1, b1, _ = call("post", "/api/auth/login",
                    json={"email": "budi@bisa.id", "password": "Salah#123"})
code2, b2, _ = call("post", "/api/auth/login",
                    json={"email": "tidak-ada@bisa.id", "password": "Salah#123"})
chk("F2 Login", "anomaly",
    "password salah / email tidak terdaftar -> 401",
    code1 == 401 and code2 == 401, (code1, b1, code2, b2))

code, body, _ = call("get", "/api/admin/parts", customer)
chk("F2 Login", "blocker", "customer bisa membuka endpoint admin (harus 403)",
    code == 403, (code, body))

# ================================================================ FITUR 3
# Analisis Keluhan Kerusakan
KELUHAN = "Rem depan bunyi berdecit dan pedal terasa blong"
code, body, _ = call("post", "/api/customer/analyze", customer,
                     json={"complaint": KELUHAN, "vehicle_id": vehicle_id})
analysis = body.get("result", {}) if code == 200 else {}
chk("F3 Analisis", "normal",
    "keluhan jelas -> muncul kerusakan + sparepart",
    code == 200 and analysis.get("damages")
    and any(i["kind"] == "part" for i in analysis.get("items", [])),
    (code, body if code != 200 else ""))

code1, b1, _ = call("post", "/api/customer/analyze", customer, json={"complaint": "   "})
code2, b2, _ = call("post", "/api/customer/analyze", customer, json={"complaint": "x" * 1001})
chk("F3 Analisis", "anomaly", "keluhan kosong atau > 1000 karakter -> 400",
    code1 == 400 and code2 == 400, (code1, b1, code2, b2))

code, body, _ = call("post", "/api/customer/analyze", customer,
                     json={"complaint": "zzqq xxyy"})
chk("F3 Analisis", "blocker", "keluhan tak dikenal tidak membuat server error 500",
    code == 200 and "result" in body, (code, body))

# ================================================================ FITUR 4
# Estimasi Biaya Servis
est = analysis.get("estimate_min", 0) or 0
est_max = analysis.get("estimate_max", 0) or 0
kinds = {i["kind"] for i in analysis.get("items", [])}
chk("F4 Estimasi", "normal",
    "estimasi memuat sparepart dan jasa dengan rentang harga wajar",
    kinds >= {"part", "service"} and est > 0 and est_max > est, (kinds, est, est_max))

code, body, _ = call("post", "/api/customer/analyze", customer,
                     json={"complaint": "zzqq xxyy"})
res = body.get("result", {}) if code == 200 else {}
chk("F4 Estimasi", "anomaly",
    "keluhan tidak cocok katalog -> tetap 200 (degradasi rapi)",
    code == 200 and res.get("estimate_min") is not None, (code, body))

code, body, _ = call("get", "/api/admin/parts", admin)
harga = {p["id"]: float(p["price"]) for p in body["parts"]}
salah = [(i.get("part_id"), float(i["unit_price"]), harga.get(i.get("part_id")))
         for i in analysis.get("items", []) if i["kind"] == "part"]
salah = [s for s in salah if s[2] is not None and abs(s[1] - s[2]) > 0.5]
chk("F4 Estimasi", "blocker", "harga estimasi sama dengan master sparepart",
    not salah, salah[:3])

# ================================================================ FITUR 5
# Buat Tiket Servis
payload = {
    "vehicle_id": vehicle_id,
    "complaint": KELUHAN,
    "items": analysis["items"],
    "estimate_min": analysis["estimate_min"],
    "estimate_max": analysis["estimate_max"],
}
code, body, _ = call("post", "/api/tickets", customer, json=payload)
t1 = body["ticket"]["id"] if code == 201 else None
chk("F5 Buat Tiket", "normal", "buat tiket dari hasil analisis -> 201 + nomor BISA-",
    code == 201 and body["ticket"]["code"].startswith("BISA-"), (code, body))

code1, b1, _ = call("post", "/api/tickets", customer, json={**payload, "items": []})
code2, b2, _ = call("post", "/api/tickets", customer, json={**payload, "complaint": "pendek"})
chk("F5 Buat Tiket", "anomaly", "tiket tanpa item / keluhan < 10 karakter -> 400",
    code1 == 400 and code2 == 400, (code1, b1, code2, b2))

code, body, _ = call("post", "/api/tickets", customer, json={**payload, "items": [
    {"kind": "part", "part_id": part_a, "name": "Diubah", "qty": 1, "unit_price": 1}]})
chk("F5 Buat Tiket", "blocker", "kirim unit_price:1 -> total tetap harga katalog (Rp50.000)",
    code == 201 and float(body["ticket"]["total_amount"]) == 50000,
    (code, body.get("ticket", {}).get("total_amount") if code == 201 else body))

# ================================================================ FITUR 6
# Antrean & Klaim Tiket Mekanik
code, body, _ = call("get", "/api/workshop/board", mekanik)
buckets = set(body.get("buckets", {}))
code2, b2, _ = call("post", f"/api/workshop/tickets/{t1}/claim", mekanik)
chk("F6 Antrean", "normal",
    "board 3 bucket + mekanik klaim tiket -> status dikerjakan",
    buckets == {"menunggu", "dikerjakan", "selesai_pengerjaan"}
    and code2 == 200 and b2["ticket"]["status"] == "dikerjakan",
    (buckets, code2, b2))

code, body, _ = call("post", f"/api/workshop/tickets/{t1}/claim", mekanik2)
chk("F6 Antrean", "anomaly", "mekanik lain klaim tiket yang sudah terklaim -> 409",
    code == 409, (code, body))

code, body, _ = call("get", f"/api/tickets/{t1}", mekanik2)
chk("F6 Antrean", "blocker", "mekanik lain membuka detail tiket orang (harus 403)",
    code == 403, (code, body))

# ================================================================ FITUR 7
# Tambahan Item oleh Mekanik
code, body, _ = call("post", f"/api/workshop/tickets/{t1}/items", mekanik, json={
    "kind": "part", "part_id": part_a, "qty": 1, "reason": "Kampas aus tidak rata"})
ok1 = code == 201 and body["ticket"]["pending_count"] == 1
code, body, _ = call("post", f"/api/workshop/tickets/{t1}/items", mekanik, json={
    "kind": "service", "service_id": service_id, "qty": 1, "reason": "Bubut cakram"})
ok2 = code == 201 and body["ticket"]["pending_count"] == 2
code_fin, b_fin, _ = call("post", f"/api/workshop/tickets/{t1}/finish", mekanik)
chk("F7 Tambahan", "normal",
    "ajukan tambahan sparepart + jasa -> 201, finish ditolak 409 selama masih pending",
    ok1 and ok2 and code_fin == 409, (ok1, ok2, code_fin, b_fin))

code, body, _ = call("post", f"/api/workshop/tickets/{t1}/items", mekanik, json={
    "kind": "part", "part_id": part_b, "qty": 99, "reason": "Butuh banyak"})
chk("F7 Tambahan", "anomaly", "qty melebihi stok -> 409", code == 409, (code, body))

code, body, _ = call("get", f"/api/tickets/{t1}", customer)
total_pending = float(body["ticket"]["total_amount"])
base = float(analysis["items"] and sum(i["unit_price"] * i["qty"] for i in analysis["items"]))
chk("F7 Tambahan", "blocker",
    "item tambahan belum masuk total tagihan sebelum disetujui",
    abs(total_pending - base) < 1, (total_pending, base))

# ================================================================ FITUR 8
# Notifikasi & Persetujuan Item
code, body, _ = call("get", f"/api/tickets/{t1}", customer)
pending = [i for i in body["ticket"]["items"] if i["approval_status"] == "pending"]
total_before = float(body["ticket"]["total_amount"])
approve_id, reject_id = pending[0]["id"], pending[1]["id"]
harga_approve = float(pending[0]["unit_price"]) * int(pending[0]["qty"])
code, body, _ = call("post", f"/api/tickets/{t1}/decision", customer,
                     json={"item_id": approve_id, "decision": "approved"})
total_after = float(body["ticket"]["total_amount"]) if code == 200 else 0
chk("F8 Persetujuan", "normal", "customer setujui item -> total naik sebesar harga item",
    code == 200 and abs((total_after - total_before) - harga_approve) < 1,
    (code, total_before, total_after, harga_approve))

code, body, _ = call("post", f"/api/tickets/{t1}/decision", customer,
                     json={"item_id": approve_id, "decision": "approved"})
chk("F8 Persetujuan", "anomaly", "merespons ulang item yang sama -> 409",
    code == 409, (code, body))

code, body, _ = call("post", f"/api/tickets/{t1}/decision", customer,
                     json={"item_id": reject_id, "decision": "rejected"})
total_reject = float(body["ticket"]["total_amount"]) if code == 200 else -1
code2, b2, _ = call("get", f"/api/tickets/{t1}", customer)
item_rej = [i for i in b2["ticket"]["items"] if i["id"] == reject_id][0]
chk("F8 Persetujuan", "blocker",
    "item yang ditolak tidak dihitung ke total tagihan",
    code == 200 and abs(total_reject - total_after) < 1
    and item_rej["approval_status"] == "rejected",
    (code, total_after, total_reject, item_rej["approval_status"]))

# ================================================================ FITUR 9
# Kasir, Pembayaran & Stok Otomatis
code, body, _ = call("get", f"/api/admin/parts", admin)
stok_before = [p for p in body["parts"] if p["id"] == part_a][0]["stock"]
code, body, _ = call("post", f"/api/workshop/tickets/{t1}/finish", mekanik)
ok_finish = code == 200 and body["ticket"]["status"] == "selesai_pengerjaan"
code, body, _ = call("post", f"/api/admin/cashier/{t1}/pay", admin, json={"method": "qris"})
ok_pay = code == 200 and body["ticket"]["status"] == "selesai" \
    and body["ticket"]["invoice_number"].startswith("INV-")
code, body, _ = call("get", "/api/admin/parts", admin)
stok_after = [p for p in body["parts"] if p["id"] == part_a][0]["stock"]
chk("F9 Kasir", "normal",
    "bayar QRIS -> status selesai + nomor nota, stok terpotong",
    ok_finish and ok_pay and stok_after == stok_before - 1,
    (ok_finish, ok_pay, stok_before, stok_after))

code, body, _ = call("post", "/api/tickets", customer, json=payload)
t2 = body["ticket"]["id"]
call("post", f"/api/workshop/tickets/{t2}/claim", mekanik)
code, body, _ = call("post", f"/api/admin/cashier/{t2}/pay", admin, json={"method": "tunai"})
chk("F9 Kasir", "anomaly", "bayar tiket yang masih dikerjakan -> 409", code == 409, (code, body))

code, body, _ = call("post", f"/api/admin/cashier/{t1}/pay", admin, json={"method": "tunai"})
chk("F9 Kasir", "blocker", "tiket yang sudah lunas tidak bisa dibayar dua kali -> 409",
    code == 409, (code, body))

# ================================================================ FITUR 10
# Nota Digital, Riwayat & Laporan
code, body, _ = call("get", f"/api/tickets/{t1}/nota", customer)
ok_nota = code == 200 and body["nota"]["invoice_number"] and body["nota"]["total"] > 0
code2, _, resp2 = call("get", "/api/admin/dashboard/export.csv?period=month", admin)
csv_text = resp2.data.decode("utf-8-sig", "replace") if code2 == 200 else ""
ok_csv = code2 == 200 and "Nomor Nota" in csv_text and "TOTAL" in csv_text
chk("F10 Nota", "normal", "nota tiket lunas berisi invoice + total, ekspor CSV berisi TOTAL",
    ok_nota and ok_csv, (code, code2, csv_text[:120]))

code, body, _ = call("get", f"/api/tickets/{t2}/nota", customer)
chk("F10 Nota", "anomaly", "buka nota sebelum dibayar -> 409", code == 409, (code, body))

code, body, _ = call("get", f"/api/tickets/{t1}/nota", customer2)
chk("F10 Nota", "blocker", "customer lain membuka nota orang (harus 403)",
    code == 403, (code, body))

# ------------------------------------------------------------------ ringkas
print()
total = len(results)
passed = sum(1 for r in results if r[3])
print(f"TOTAL {total} kasus | PASS {passed} | FAIL {total - passed}")
if total != passed:
    print("Gagal:")
    for fitur, kind, name, ok in results:
        if not ok:
            print(f"  - {fitur} [{kind}] {name}")
sys.exit(0 if total == passed else 1)
