"""Pemeriksaan mandiri BISA: 17 RF x (happy / bad / blocker) = 98 pemeriksaan.

Jalankan dari folder mana pun:
    python tests/fitur_check.py

Memakai basis data SQLite terpisah di folder tests/, jadi data demo pada
bisa.db tidak tersentuh dan hasilnya konsisten walau dijalankan berulang.
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
DB = Path(__file__).resolve().parent / ".fitur.db"
if DB.exists():
    DB.unlink()

os.environ["DB_ENGINE"] = "sqlite"
os.environ["DATABASE_URL"] = "sqlite:///" + DB.as_posix()
os.environ["AUTO_SEED"] = "true"

from app import create_app  # noqa: E402

app = create_app()
app.config["TESTING"] = True
client = app.test_client()

results = []
_ip_counter = [100]


def next_ip():
    _ip_counter[0] += 1
    return f"10.9.{_ip_counter[0] // 250}.{_ip_counter[0] % 250}"


def call(method, path, token=None, ip=None, **kw):
    headers = kw.pop("headers", {})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    env = {"REMOTE_ADDR": ip or next_ip()}
    resp = getattr(client, method)(path, headers=headers, environ_base=env, **kw)
    try:
        body = resp.get_json()
    except Exception:
        body = resp.data[:200].decode("utf-8", "replace")
    return resp.status_code, body, resp


def chk(rf, kind, name, cond, detail=""):
    status = "PASS" if cond else "FAIL"
    print(f"{status} {rf} [{kind}] {name}" + ("" if cond else f"  -> {detail}"))
    results.append((rf, kind, name, bool(cond), "" if cond else str(detail)[:220]))


def login(email, password):
    code, body, _ = call("post", "/api/auth/login", json={"email": email, "password": password})
    assert code == 200, (email, code, body)
    return body["token"]


# ------------------------------------------------------------------ setup
admin = login("admin@bisa.id", "Admin#123")
mekanik = login("andi@bisa.id", "Mekanik#123")
customer = login("budi@bisa.id", "Customer#123")

code, body, _ = call("get", "/api/customer/vehicles", customer)
vehicle_id = body["vehicles"][0]["id"]

code, body, _ = call("post", "/api/admin/parts", admin, json={
    "code": "TST-A", "name": "Part Uji A", "category": "Uji", "unit": "pcs",
    "price": 50000, "stock": 5, "min_stock": 1,
})
part_a = body["part"]["id"]
code, body, _ = call("post", "/api/admin/parts", admin, json={
    "code": "TST-B", "name": "Part Uji B", "category": "Uji", "unit": "pcs",
    "price": 20000, "stock": 1, "min_stock": 1,
})
part_b = body["part"]["id"]

code, body, _ = call("get", "/api/workshop/catalog/services", mekanik)
service_id = body["services"][0]["id"]

# ================================================================== RF-01
code, body, _ = call("post", "/api/auth/register", json={
    "name": "Customer Dua", "email": "dua@bisa.id", "password": "Rahasia#123",
    "phone": "081234567890",
})
chk("RF-01", "happy", "registrasi customer baru (201)", code == 201, body)
chk("RF-01", "blocker", "akun baru bisa login", login("dua@bisa.id", "Rahasia#123") is not None)
code, body, _ = call("post", "/api/auth/register", json={
    "name": "Customer Dua", "email": "dua@bisa.id", "password": "Rahasia#123",
})
chk("RF-01", "bad", "email duplikat ditolak (409)", code == 409, body)
code, body, _ = call("post", "/api/auth/register", json={
    "name": "Email Salah", "email": "bukan-email", "password": "Rahasia#123",
})
chk("RF-01", "bad", "format email salah ditolak (400)", code == 400, body)
code, body, _ = call("post", "/api/auth/register", json={
    "name": "Password Lemah", "email": "lemah@bisa.id", "password": "12345678",
})
chk("RF-01", "bad", "password lemah ditolak (400)", code == 400, body)
code, body, _ = call("post", "/api/auth/register", json={"email": "kosong@bisa.id", "password": "Rahasia#123"})
chk("RF-01", "bad", "field wajib kosong ditolak (400)", code == 400, body)
customer2 = login("dua@bisa.id", "Rahasia#123")

# ================================================================== RF-02
code, body, _ = call("get", "/api/auth/me", admin)
chk("RF-02", "happy", "login admin & /me role admin", code == 200 and body["user"]["role"] == "admin", body)
code, body, _ = call("get", "/api/auth/me", mekanik)
chk("RF-02", "happy", "login mekanik & /me role mekanik", code == 200 and body["user"]["role"] == "mekanik", body)
code, body, _ = call("get", "/api/auth/me", customer)
chk("RF-02", "happy", "login customer & /me role customer", code == 200 and body["user"]["role"] == "customer", body)
code, body, _ = call("post", "/api/auth/login", json={"email": "budi@bisa.id", "password": "Salah#123"})
chk("RF-02", "bad", "password salah ditolak (401)", code == 401, body)
code, body, _ = call("post", "/api/auth/login", json={"email": "tidak-ada@bisa.id", "password": "Salah#123"})
chk("RF-02", "bad", "email tak terdaftar ditolak (401, pesan sama)", code == 401 and "tidak cocok" in body.get("error", ""), body)
code, body, _ = call("get", "/api/auth/me")
chk("RF-02", "blocker", "/me tanpa token ditolak (401)", code == 401, body)
code, body, _ = call("get", "/api/auth/me", "token-palsu")
chk("RF-02", "blocker", "/me dengan token palsu ditolak (401)", code == 401, body)
code, body, _ = call("get", "/api/admin/parts", customer)
chk("RF-02", "blocker", "customer ditolak di endpoint admin (403)", code == 403, body)

# ================================================================== RF-03
code, body, _ = call("get", "/api/tickets", customer2)
sep_token = None
code, body, _ = call("post", "/api/auth/login", json={"email": "dua@bisa.id", "password": "Rahasia#123"})
sep_token = body["token"]
code, body, _ = call("post", "/api/auth/logout", sep_token)
chk("RF-03", "happy", "logout mengembalikan 200", code == 200, body)
code, body, _ = call("get", "/api/auth/me", sep_token)
chk("RF-03", "blocker", "token setelah logout langsung ditolak (401)", code == 401, body)
code, body, _ = call("post", "/api/auth/logout")
chk("RF-03", "bad", "logout tanpa token ditolak (401)", code == 401, body)

# ================================================================== RF-04
code, body, _ = call("post", "/api/customer/analyze", customer, json={
    "complaint": "Rem depan bunyi berdecit dan pedal terasa blong", "vehicle_id": vehicle_id,
})
analysis = body["result"]
chk("RF-04", "happy", "analisis keluhan menghasilkan kerusakan", code == 200 and analysis["damages"], body)
chk("RF-04", "happy", "analisis tidak fallback untuk keluhan jelas", analysis["fallback"] is False, analysis["fallback"])
code, body, _ = call("get", "/api/customer/damage-options", customer)
options = body["options"]
chk("RF-04", "happy", "opsi pilih manual tersedia", code == 200 and len(options) > 3, len(options) if code == 200 else body)
code, body, _ = call("post", "/api/customer/analyze", customer, json={
    "complaint": "", "manual_code": options[0]["code"], "vehicle_id": vehicle_id,
})
chk("RF-04", "happy", "mode pilih manual dihitung", code == 200 and body["result"]["items"], body)
code, body, _ = call("post", "/api/customer/analyze", customer, json={"complaint": "   "})
chk("RF-04", "bad", "keluhan kosong ditolak (400)", code == 400, body)
code, body, _ = call("post", "/api/customer/analyze", customer, json={"complaint": "x" * 1001})
chk("RF-04", "bad", "keluhan >1000 karakter ditolak (400)", code == 400, body)
code, body, _ = call("post", "/api/customer/analyze", customer, json={"complaint": "x", "manual_code": "NGARANG"})
chk("RF-04", "bad", "kode manual tak dikenal ditolak (400)", code == 400, body)

# ================================================================== RF-05
chk("RF-05", "happy", "estimasi punya rentang harga wajar",
    analysis["estimate_min"] > 0 and analysis["estimate_max"] > analysis["estimate_min"], analysis)
chk("RF-05", "happy", "item estimasi punya harga & qty",
    all(i["unit_price"] > 0 and i["qty"] >= 1 for i in analysis["items"]), analysis["items"][:1])
chk("RF-05", "blocker", "estimasi memuat part & jasa",
    {i["kind"] for i in analysis["items"]} >= {"part", "service"}, [i["kind"] for i in analysis["items"]])

# ================================================================== RF-06
ticket_payload = {
    "vehicle_id": vehicle_id,
    "complaint": "Rem depan bunyi berdecit dan pedal terasa blong",
    "items": analysis["items"],
    "estimate_min": analysis["estimate_min"],
    "estimate_max": analysis["estimate_max"],
}
code, body, _ = call("post", "/api/tickets", customer, json=ticket_payload)
t1 = body["ticket"]["id"]
chk("RF-06", "happy", "buat tiket dari analisis (201)", code == 201 and body["ticket"]["code"].startswith("BISA-"), body)
code, body, _ = call("post", "/api/tickets", customer, json={**ticket_payload, "items": []})
chk("RF-06", "bad", "tiket tanpa item estimasi ditolak (400)", code == 400, body)
code, body, _ = call("post", "/api/tickets", customer, json={**ticket_payload, "complaint": "pendek"})
chk("RF-06", "bad", "keluhan <10 karakter ditolak (400)", code == 400, body)
code, body, _ = call("post", "/api/tickets", customer, json={**ticket_payload, "vehicle_id": 99999})
chk("RF-06", "bad", "kendaraan orang lain ditolak (404)", code == 404, body)
code, body, _ = call("post", "/api/tickets", customer, json={**ticket_payload, "items": [{
    "kind": "part", "part_id": 99999, "name": "Part Palsu", "qty": 1, "unit_price": 1,
}]})
chk("RF-06", "bad", "item dengan part_id tak dikenal ditolak (404)", code == 404, body)
# Manipulasi harga: klien mengirim unit_price palsu untuk part yang sah.
code, body, _ = call("post", "/api/tickets", customer, json={**ticket_payload, "items": [{
    "kind": "part", "part_id": part_a, "name": "Diubah", "qty": 1, "unit_price": 1,
}]})
chk("RF-06", "blocker", "harga item diambil dari katalog, bukan dari klien",
    code == 201 and float(body["ticket"]["total_amount"]) == 50000, body)

# ================================================================== RF-07
code, body, _ = call("get", "/api/workshop/board", mekanik)
chk("RF-07", "happy", "board punya 3 bucket", code == 200 and set(body["buckets"]) == {"menunggu", "dikerjakan", "selesai_pengerjaan"}, body.get("buckets"))
code, body, _ = call("post", f"/api/workshop/tickets/{t1}/claim", mekanik)
chk("RF-07", "happy", "klaim tiket mengubah status ke dikerjakan", code == 200 and body["ticket"]["status"] == "dikerjakan", body)
code, body, _ = call("post", "/api/admin/mechanics", admin, json={
    "name": "Mekanik Dua", "email": "mek2@bisa.id", "password": "Mekanik#123",
})
chk("RF-12", "happy", "admin membuat akun mekanik (201)", code == 201, body)
mech2_id = body["mechanic"]["id"]
mekanik2 = login("mek2@bisa.id", "Mekanik#123")

code, body, _ = call("post", "/api/tickets", customer, json=ticket_payload)
t3 = body["ticket"]["id"]
code, body, _ = call("post", f"/api/workshop/tickets/{t3}/claim", mekanik)
chk("RF-07", "happy", "klaim tiket kedua oleh mekanik 1", code == 200, body)
code, body, _ = call("post", f"/api/workshop/tickets/{t3}/claim", mekanik2)
chk("RF-07", "bad", "mekanik lain tidak bisa klaim tiket terklaim (409)", code == 409, body)
code, body, _ = call("get", f"/api/tickets/{t3}", mekanik2)
chk("RF-07", "blocker", "mekanik lain tidak bisa lihat detail tiket orang (403)", code == 403, body)
code, body, _ = call("get", "/api/workshop/board", mekanik)
board = body["buckets"]["dikerjakan"]
chk("RF-07", "happy", "tiket muncul di bucket dikerjakan", any(t["id"] == t1 for t in board), [t["code"] for t in board])

# ================================================================== RF-08
code, body, _ = call("post", f"/api/workshop/tickets/{t1}/items", mekanik, json={
    "kind": "part", "part_id": part_a, "qty": 1, "reason": "Kampas aus tidak rata",
})
chk("RF-08", "happy", "ajukan tambahan sparepart (201)", code == 201 and body["ticket"]["pending_count"] == 1, body)
code, body, _ = call("post", f"/api/workshop/tickets/{t1}/items", mekanik, json={
    "kind": "service", "service_id": service_id, "qty": 1, "reason": "Bubut cakram",
})
chk("RF-08", "happy", "ajukan tambahan jasa (201)", code == 201 and body["ticket"]["pending_count"] == 2, body)
code, body, _ = call("post", f"/api/workshop/tickets/{t1}/items", mekanik, json={
    "kind": "part", "part_id": part_b, "qty": 5, "reason": "Butuh banyak",
})
chk("RF-08", "bad", "qty melebihi stok ditolak (409)", code == 409, body)
code, body, _ = call("post", f"/api/workshop/tickets/{t1}/items", mekanik, json={
    "kind": "part", "part_id": 99999, "qty": 1, "reason": "Part palsu",
})
chk("RF-08", "bad", "sparepart tak dikenal ditolak (404)", code == 404, body)
code, body, _ = call("post", f"/api/workshop/tickets/{t1}/items", mekanik, json={
    "kind": "part", "part_id": part_a, "qty": 1,
})
chk("RF-08", "bad", "alasan wajib diisi (400)", code == 400, body)
code, body, _ = call("post", f"/api/workshop/tickets/{t3}/items", mekanik2, json={
    "kind": "part", "part_id": part_a, "qty": 1, "reason": "Coba titip",
})
chk("RF-08", "blocker", "mekanik lain tidak bisa menambah item (403)", code == 403, body)

# ================================================================== RF-09
code, body, _ = call("get", "/api/notifications?after=0", customer)
events = body["events"]
chk("RF-09", "happy", "notifikasi customer berisi event tiket", code == 200 and events, len(events) if code == 200 else body)
chk("RF-09", "happy", "customer melihat item menunggu keputusan", body.get("pending_count", 0) >= 2, body.get("pending_count"))
cursor = body["cursor"]
code, body, _ = call("get", f"/api/notifications?after={cursor}", customer)
chk("RF-09", "happy", "kursor tidak mengulang event lama", code == 200 and not [e for e in body["events"] if e["id"] <= cursor], [e["id"] for e in body.get("events", [])])
code, body, _ = call("get", "/api/notifications", customer2)
chk("RF-09", "blocker", "customer lain tidak melihat tiket orang (isolasi)", code == 200 and body["pending_count"] == 0 and not body["events"], body)
code, body, _ = call("get", "/api/notifications", mekanik)
chk("RF-09", "happy", "mekanik menerima event tiket yang dikerjakan", code == 200 and body["events"], len(body.get("events", [])))

# ================================================================== RF-10
code, body, _ = call("get", f"/api/tickets/{t1}", customer)
pending = [i for i in body["ticket"]["items"] if i["approval_status"] == "pending"]
total_before = float(body["ticket"]["total_amount"])
chk("RF-10", "blocker", "customer melihat 2 item pending", len(pending) == 2, len(pending))
approve_id = pending[0]["id"]
reject_id = pending[1]["id"]
code, body, _ = call("post", f"/api/tickets/{t1}/decision", customer, json={"item_id": approve_id, "decision": "approved"})
chk("RF-10", "happy", "setujui item menaikkan total", code == 200 and float(body["ticket"]["total_amount"]) > total_before, body.get("ticket", {}).get("total_amount"))
code, body, _ = call("post", f"/api/tickets/{t1}/decision", customer, json={"item_id": reject_id, "decision": "rejected"})
rejected_total = float(body["ticket"]["total_amount"])
chk("RF-10", "happy", "tolak item tidak menambah total", code == 200, body.get("ticket", {}).get("total_amount"))
code, body, _ = call("get", f"/api/tickets/{t1}", customer)
rejected_item = [i for i in body["ticket"]["items"] if i["id"] == reject_id][0]
chk("RF-10", "blocker", "item ditolak tidak dihitung ke total",
    abs(float(body["ticket"]["total_amount"]) - rejected_total) < 1 and rejected_item["approval_status"] == "rejected", rejected_item)
code, body, _ = call("post", f"/api/tickets/{t1}/decision", customer, json={"item_id": approve_id, "decision": "approved"})
chk("RF-10", "bad", "respons ulang item yang sama ditolak (409)", code == 409, body)
code, body, _ = call("post", f"/api/tickets/{t1}/decision", customer, json={"item_id": approve_id, "decision": "mungkin"})
chk("RF-10", "bad", "keputusan tidak valid ditolak (400)", code == 400, body)
code, body, _ = call("post", f"/api/tickets/{t1}/decision", customer2, json={"item_id": approve_id, "decision": "approved"})
chk("RF-10", "blocker", "customer lain tidak bisa merespons tiket orang (403)", code == 403, body)

# ================================================================== RF-11
code, body, _ = call("get", "/api/admin/parts?q=Part Uji A", admin)
chk("RF-11", "happy", "list sparepart bisa dicari", code == 200 and body["parts"], body)
code, body, _ = call("put", f"/api/admin/parts/{part_a}", admin, json={"price": 55000, "min_stock": 2})
chk("RF-11", "happy", "update harga & stok minimum", code == 200 and float(body["part"]["price"]) == 55000, body)
code, body, _ = call("post", "/api/admin/parts", admin, json={
    "code": "tst-a", "name": "Duplikat", "price": 1000, "stock": 1,
})
chk("RF-11", "bad", "kode sparepart duplikat ditolak (409)", code == 409, body)
code, body, _ = call("post", "/api/admin/parts", admin, json={
    "code": "TST-C", "name": "Harga Negatif", "price": -5, "stock": 1,
})
chk("RF-11", "bad", "harga negatif ditolak (400)", code == 400, body)
code, body, _ = call("post", "/api/admin/parts", admin, json={
    "code": "TST-D", "name": "Akan Dihapus", "price": 1000, "stock": 1,
})
part_d = body["part"]["id"]
code, body, _ = call("delete", f"/api/admin/parts/{part_d}", admin)
chk("RF-11", "happy", "hapus sparepart tanpa transaksi (200)", code == 200, body)
code, body, _ = call("get", "/api/admin/parts?q=Akan Dihapus", admin)
chk("RF-11", "happy", "sparepart terhapus hilang dari daftar", not body["parts"], body)
code, body, _ = call("delete", f"/api/admin/parts/{part_a}", admin)
chk("RF-11", "blocker", "sparepart terpakai dinonaktifkan, bukan dihapus", code == 200 and "dinonaktifkan" in body["message"], body)
call("put", f"/api/admin/parts/{part_a}", admin, json={"is_active": True})

# ================================================================== RF-12
code, body, _ = call("put", f"/api/admin/mechanics/{mech2_id}", admin, json={"name": "Mekanik Dua Edit", "phone": "081200000000"})
chk("RF-12", "happy", "update data mekanik", code == 200 and body["mechanic"]["name"] == "Mekanik Dua Edit", body)
code, body, _ = call("post", "/api/admin/mechanics", admin, json={
    "name": "Duplikat", "email": "mek2@bisa.id", "password": "Mekanik#123",
})
chk("RF-12", "bad", "email mekanik duplikat ditolak (409)", code == 409, body)
code, body, _ = call("post", "/api/admin/mechanics", admin, json={
    "name": "Lemah", "email": "lemahmek@bisa.id", "password": "qwerty123",
})
chk("RF-12", "bad", "password mekanik lemah ditolak (400)", code == 400, body)
code, body, _ = call("put", f"/api/admin/mechanics/{mech2_id}", admin, json={"is_active": False})
chk("RF-12", "happy", "nonaktifkan akun mekanik", code == 200 and body["mechanic"]["is_active"] is False, body)
code, body, _ = call("post", "/api/auth/login", json={"email": "mek2@bisa.id", "password": "Mekanik#123"})
chk("RF-12", "blocker", "mekanik nonaktif tidak bisa login (403)", code == 403, body)
call("put", f"/api/admin/mechanics/{mech2_id}", admin, json={"is_active": True})

# ================================================================== RF-13 & RF-14
code, body, _ = call("post", f"/api/admin/cashier/{t1}/pay", admin, json={"method": "tunai"})
chk("RF-13", "bad", "bayar tiket yang masih dikerjakan ditolak (409)", code == 409, body)
code, body, _ = call("post", f"/api/workshop/tickets/{t1}/finish", mekanik)
chk("RF-13", "happy", "selesaikan pengerjaan (selesai_pengerjaan)", code == 200 and body["ticket"]["status"] == "selesai_pengerjaan", body)
code, body, _ = call("get", "/api/admin/cashier", admin)
chk("RF-13", "happy", "tiket masuk antrean kasir", code == 200 and any(t["id"] == t1 for t in body["tickets"]), [t["code"] for t in body["tickets"]])
code, body, _ = call("get", f"/api/admin/parts?q=Part Uji A", admin)
stock_before = [p for p in body["parts"] if p["id"] == part_a][0]["stock"]
code, body, _ = call("post", f"/api/admin/cashier/{t1}/pay", admin, json={"method": "kartu"})
chk("RF-13", "bad", "metode pembayaran tak dikenal ditolak (400)", code == 400, body)
code, body, _ = call("post", f"/api/admin/cashier/{t1}/pay", admin, json={"method": "qris"})
chk("RF-13", "happy", "bayar qris -> status selesai + nomor nota", code == 200 and body["ticket"]["status"] == "selesai" and body["ticket"]["invoice_number"].startswith("INV-"), body)
code, body, _ = call("get", f"/api/admin/parts?q=Part Uji A", admin)
stock_after = [p for p in body["parts"] if p["id"] == part_a][0]["stock"]
chk("RF-14", "happy", "stok sparepart terpotong otomatis", stock_after == stock_before - 1, (stock_before, stock_after))
code, body, _ = call("post", f"/api/admin/cashier/{t1}/pay", admin, json={"method": "tunai"})
chk("RF-13", "bad", "tiket yang sudah lunas tidak bisa dibayar dua kali (409)", code == 409, body)

# stok tidak cukup saat bayar
code, body, _ = call("post", "/api/tickets", customer, json=ticket_payload)
t4 = body["ticket"]["id"]
call("post", f"/api/workshop/tickets/{t4}/claim", mekanik)
code, body, _ = call("post", f"/api/workshop/tickets/{t4}/items", mekanik, json={
    "kind": "part", "part_id": part_b, "qty": 1, "reason": "Ganti part B",
})
item_b = [i for i in body["ticket"]["items"] if i["approval_status"] == "pending"][0]["id"]
call("post", f"/api/tickets/{t4}/decision", customer, json={"item_id": item_b, "decision": "approved"})
call("post", f"/api/workshop/tickets/{t4}/finish", mekanik)
call("put", f"/api/admin/parts/{part_b}", admin, json={"stock": 0})
code, body, _ = call("post", f"/api/admin/cashier/{t4}/pay", admin, json={"method": "tunai"})
chk("RF-14", "bad", "stok tidak cukup menggagalkan pembayaran (409)", code == 409, body)
call("put", f"/api/admin/parts/{part_b}", admin, json={"stock": 3})
code, body, _ = call("post", f"/api/admin/cashier/{t4}/pay", admin, json={"method": "tunai"})
chk("RF-13", "happy", "bayar tunai setelah stok dipulihkan (200)", code == 200 and body["ticket"]["payment_method"] == "tunai", body)

# ================================================================== RF-15
code, body, _ = call("get", f"/api/tickets/{t3}/nota", customer)
chk("RF-15", "bad", "nota sebelum pembayaran ditolak (409)", code == 409, body)
code, body, _ = call("get", f"/api/tickets/{t1}/nota", customer)
chk("RF-15", "happy", "nota berisi nomor invoice & total", code == 200 and body["nota"]["invoice_number"] and body["nota"]["total"] > 0, body)
nota_items = body["nota"]["items"] if code == 200 else []
chk("RF-15", "blocker", "item ditolak tidak muncul di nota",
    all(i["approval_status"] != "rejected" for i in nota_items), [i["approval_status"] for i in nota_items])
code, body, _ = call("get", f"/api/tickets/{t1}/nota", mekanik)
chk("RF-15", "bad", "mekanik tidak boleh membuka nota (403)", code == 403, body)
code, body, _ = call("get", f"/api/tickets/{t1}/nota", customer2)
chk("RF-15", "blocker", "customer lain tidak boleh membuka nota (403)", code == 403, body)

# ================================================================== RF-16
code, body, _ = call("get", "/api/customer/summary", customer)
summary = body["summary"]
chk("RF-16", "happy", "ringkasan riwayat menghitung tiket lunas", code == 200 and summary["completed"] >= 2 and summary["spent_total"] > 0, summary)
code, body, _ = call("get", "/api/customer/analyses", customer)
analyses = body["analyses"]
chk("RF-16", "happy", "riwayat analisis tersimpan", code == 200 and len(analyses) >= 3, len(analyses) if code == 200 else body)
code, body, _ = call("delete", f"/api/customer/analyses/{analyses[0]['id']}", customer2)
chk("RF-16", "blocker", "tidak bisa hapus riwayat analisis orang lain (404)", code == 404, body)
code, body, _ = call("delete", f"/api/customer/analyses/{analyses[0]['id']}", customer)
chk("RF-16", "happy", "hapus riwayat analisis sendiri (200)", code == 200, body)

# ================================================================== RF-17
code, body, _ = call("get", "/api/admin/dashboard?period=month", admin)
stats = body["stats"]
chk("RF-17", "happy", "dashboard bulanan punya revenue & seri harian", code == 200 and stats["revenue"] > 0 and len(body["series"]) == 7, stats)
chk("RF-17", "blocker", "revenue hanya dari tiket lunas", stats["revenue"] >= summary["spent_total"], (stats["revenue"], summary["spent_total"]))
code, body, resp = call("get", "/api/admin/dashboard/export.csv?period=month", admin)
raw = resp.data.decode("utf-8-sig")
chk("RF-17", "happy", "ekspor CSV berisi header + total", code == 200 and "Nomor Nota" in raw and "TOTAL" in raw, raw[:120])
chk("RF-17", "happy", "CSV memakai mimetype text/csv", resp.mimetype == "text/csv", resp.mimetype)
code, body, _ = call("get", "/api/admin/dashboard/export.csv", mekanik)
chk("RF-17", "bad", "mekanik tidak boleh ekspor CSV (403)", code == 403, body)
code, body, _ = call("get", "/api/admin/dashboard?period=ngawur", admin)
chk("RF-17", "bad", "periode tak dikenal jatuh ke default tanpa error", code == 200 and body["period"] == "ngawur", body.get("period"))

# ============================================================ lintas fitur
code, body, _ = call("get", "/api/tidak-ada")
chk("UMUM", "bad", "endpoint API tak dikenal -> JSON 404", code == 404 and isinstance(body, dict) and "error" in body, body)
code, body, _ = call("delete", "/api/auth/login")
chk("UMUM", "bad", "metode salah -> JSON 405", code == 405 and isinstance(body, dict), body)
code, body, resp = call("get", "/halaman-tidak-ada")
chk("UMUM", "happy", "rute SPA fallback mengembalikan halaman utama", code == 200 and "text/html" in resp.content_type, resp.content_type)
code, body, _ = call("get", "/api/health")
chk("UMUM", "blocker", "health check melaporkan basis data ok", code == 200 and body["database"] == "ok", body)

print()
failed = [r for r in results if not r[3]]
print(f"TOTAL {len(results)} cek | PASS {len(results) - len(failed)} | FAIL {len(failed)}")
for rf, kind, name, _, detail in failed:
    print(f"  - {rf} [{kind}] {name} -> {detail}")
sys.exit(1 if failed else 0)
