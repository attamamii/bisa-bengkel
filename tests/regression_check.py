"""Uji regresi bug yang ditemukan saat audit alur kerja.

Mencakup:
- admin tidak boleh mengklaim/menyelesaikan tiket (mencegah tiket nyangkut
  di status `dikerjakan` tanpa mekanik),
- ringkasan customer hanya menghitung tiket berstatus `selesai`,
- parsing `is_active` ketat untuk string "true"/"false",
- item katalog nonaktif tidak muncul di analisis, tidak bisa dibuatkan tiket,
  dan menggagalkan pembayaran sampai diaktifkan kembali.

Memakai basis data SQLite terpisah di folder tests/.
Jalankan dari folder mana pun:
    python tests/regression_check.py
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DB = Path(__file__).resolve().parent / ".regression.db"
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
_ip_counter = [300]


def next_ip():
    _ip_counter[0] += 1
    return f"10.11.{_ip_counter[0] // 250}.{_ip_counter[0] % 250}"


def call(method, path, token=None, **kw):
    headers = kw.pop("headers", {})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    resp = getattr(client, method)(
        path,
        headers=headers,
        environ_base={"REMOTE_ADDR": next_ip()},
        **kw,
    )
    try:
        body = resp.get_json()
    except Exception:
        body = resp.data[:200].decode("utf-8", "replace")
    return resp.status_code, body, resp


def chk(group, kind, name, cond, detail=""):
    status = "PASS" if cond else "FAIL"
    print(f"{status} {group} [{kind}] {name}" + ("" if cond else f"  -> {detail}"))
    results.append((group, kind, name, bool(cond), "" if cond else str(detail)[:220]))


def login(email, password):
    code, body, _ = call("post", "/api/auth/login", json={"email": email, "password": password})
    assert code == 200, (email, code, body)
    return body["token"]


admin = login("admin@bisa.id", "Admin#123")
mekanik = login("andi@bisa.id", "Mekanik#123")
customer = login("budi@bisa.id", "Customer#123")

code, body, _ = call("get", "/api/customer/vehicles", customer)
vehicle_id = body["vehicles"][0]["id"]

# ------------------------------------------------------------ REG-01 klaim tiket
code, body, _ = call("get", "/api/workshop/board", admin)
menunggu = body["buckets"]["menunggu"]
menunggu_id = menunggu[0]["id"]

code, body, _ = call("post", f"/api/workshop/tickets/{menunggu_id}/claim", admin)
chk("REG-01", "blocker", "admin ditolak mengklaim tiket (403)", code == 403, body)

code, body, _ = call("get", f"/api/tickets/{menunggu_id}", admin)
chk(
    "REG-01",
    "blocker",
    "tiket tetap menunggu setelah klaim admin ditolak",
    code == 200 and body["ticket"]["status"] == "menunggu" and body["ticket"]["mechanic"] is None,
    body,
)

code, body, _ = call("post", f"/api/workshop/tickets/{menunggu_id}/claim", mekanik)
chk(
    "REG-01",
    "happy",
    "mekanik tetap bisa mengklaim tiket (200)",
    code == 200
    and body["ticket"]["status"] == "dikerjakan"
    and body["ticket"]["mechanic"] is not None,
    body,
)

code, body, _ = call("post", f"/api/workshop/tickets/{menunggu_id}/finish", admin)
chk("REG-01", "blocker", "admin ditolak menyelesaikan pengerjaan (403)", code == 403, body)

code, body, _ = call("post", f"/api/workshop/tickets/{menunggu_id}/finish", mekanik)
chk(
    "REG-01",
    "happy",
    "mekanik bisa menyelesaikan pengerjaan (200)",
    code == 200 and body["ticket"]["status"] == "selesai_pengerjaan",
    body,
)

# ------------------------------------------------- REG-02 parsing is_active ketat
code, body, _ = call("post", "/api/admin/parts", admin, json={
    "code": "REG-BOOL", "name": "Part Boolean", "category": "Uji", "unit": "pcs",
    "price": 10000, "stock": 5, "min_stock": 1,
})
bool_part_id = body["part"]["id"]

code, body, _ = call("put", f"/api/admin/parts/{bool_part_id}", admin, json={"is_active": "false"})
chk(
    "REG-02",
    "happy",
    "part: is_active='false' menjadi nonaktif",
    code == 200 and body["part"]["is_active"] is False,
    body,
)

code, body, _ = call("put", f"/api/admin/parts/{bool_part_id}", admin, json={"is_active": "ngawur"})
chk("REG-02", "bad", "part: is_active tidak valid ditolak (400)", code == 400, body)

code, body, _ = call("put", f"/api/admin/parts/{bool_part_id}", admin, json={"is_active": True})
chk(
    "REG-02",
    "happy",
    "part: is_active=True mengaktifkan kembali",
    code == 200 and body["part"]["is_active"] is True,
    body,
)

code, body, _ = call("post", "/api/admin/services", admin, json={
    "code": "REG-SVC", "name": "Jasa Boolean", "category": "Uji", "price": 15000,
})
bool_service_id = body["service"]["id"]

code, body, _ = call("put", f"/api/admin/services/{bool_service_id}", admin, json={"is_active": "false"})
chk(
    "REG-02",
    "happy",
    "jasa: is_active='false' menjadi nonaktif",
    code == 200 and body["service"]["is_active"] is False,
    body,
)
call("put", f"/api/admin/services/{bool_service_id}", admin, json={"is_active": True})

code, body, _ = call("post", "/api/admin/mechanics", admin, json={
    "name": "Mekanik Regresi", "email": "regmek@bisa.id", "password": "Mekanik#123",
})
bool_mech_id = body["mechanic"]["id"]

code, body, _ = call("put", f"/api/admin/mechanics/{bool_mech_id}", admin, json={"is_active": "false"})
chk(
    "REG-02",
    "happy",
    "mekanik: is_active='false' menjadi nonaktif",
    code == 200 and body["mechanic"]["is_active"] is False,
    body,
)
call("put", f"/api/admin/mechanics/{bool_mech_id}", admin, json={"is_active": True})

# ------------------------------------- REG-03 item katalog nonaktif di analisis/tiket
complaint = "Rem depan bunyi berdecit dan pedal terasa blong saat mengerem"
code, body, _ = call("post", "/api/customer/analyze", customer, json={
    "complaint": complaint, "vehicle_id": vehicle_id,
})
analysis_parts = [i for i in body["result"]["items"] if i["kind"] == "part"]
chk("REG-03", "setup", "analisis menghasilkan minimal satu sparepart", bool(analysis_parts), body)
inactive_part_id = analysis_parts[0]["part_id"]

code, body, _ = call("put", f"/api/admin/parts/{inactive_part_id}", admin, json={"is_active": False})
chk("REG-03", "setup", "sparepart katalog berhasil dinonaktifkan", code == 200, body)

code, body, _ = call("post", "/api/customer/analyze", customer, json={
    "complaint": complaint, "vehicle_id": vehicle_id,
})
returned_ids = [i.get("part_id") for i in body["result"]["items"] if i["kind"] == "part"]
chk(
    "REG-03",
    "happy",
    "sparepart nonaktif tidak muncul di hasil analisis",
    inactive_part_id not in returned_ids,
    {"excluded": inactive_part_id, "returned": returned_ids},
)

code, body, _ = call("post", "/api/tickets", customer, json={
    "vehicle_id": vehicle_id,
    "complaint": "Tes membuat tiket dengan sparepart nonaktif",
    "items": [{"kind": "part", "part_id": inactive_part_id, "qty": 1}],
})
chk("REG-03", "bad", "tiket dengan sparepart nonaktif ditolak (409)", code == 409, body)

call("put", f"/api/admin/parts/{inactive_part_id}", admin, json={"is_active": True})

# ------------------------------------- REG-04 pembayaran dengan sparepart nonaktif
code, body, _ = call("post", "/api/admin/parts", admin, json={
    "code": "REG-PAY", "name": "Part Bayar", "category": "Uji", "unit": "pcs",
    "price": 20000, "stock": 5, "min_stock": 1,
})
pay_part_id = body["part"]["id"]

code, body, _ = call("post", "/api/tickets", customer, json={
    "vehicle_id": vehicle_id,
    "complaint": "Tes pembayaran dengan sparepart yang dinonaktifkan",
    "items": [{"kind": "part", "part_id": pay_part_id, "qty": 1}],
})
pay_ticket_id = body["ticket"]["id"]
chk("REG-04", "setup", "tiket uji pembayaran dibuat (201)", code == 201, body)

call("post", f"/api/workshop/tickets/{pay_ticket_id}/claim", mekanik)
code, body, _ = call("post", f"/api/workshop/tickets/{pay_ticket_id}/finish", mekanik)
chk(
    "REG-04",
    "setup",
    "tiket uji masuk antrean kasir",
    code == 200 and body["ticket"]["status"] == "selesai_pengerjaan",
    body,
)

call("put", f"/api/admin/parts/{pay_part_id}", admin, json={"is_active": False})
code, body, _ = call("post", f"/api/admin/cashier/{pay_ticket_id}/pay", admin, json={"method": "tunai"})
chk("REG-04", "bad", "pembayaran ditolak saat sparepart nonaktif (409)", code == 409, body)

call("put", f"/api/admin/parts/{pay_part_id}", admin, json={"is_active": True})
code, body, _ = call("post", f"/api/admin/cashier/{pay_ticket_id}/pay", admin, json={"method": "tunai"})
chk(
    "REG-04",
    "happy",
    "pembayaran berhasil setelah sparepart diaktifkan kembali (200)",
    code == 200 and body["ticket"]["status"] == "selesai",
    body,
)

# ------------------------------------------------- REG-05 ringkasan customer
code, body, _ = call("get", "/api/customer/summary", customer)
before = body["summary"]

code, body, _ = call("post", "/api/tickets", customer, json={
    "vehicle_id": vehicle_id,
    "complaint": "Tiket aktif tidak boleh dihitung sebagai tiket selesai",
    "items": [{"kind": "part", "part_id": pay_part_id, "qty": 1}],
})
chk("REG-05", "setup", "tiket aktif baru dibuat (201)", code == 201, body)

code, body, _ = call("get", "/api/customer/summary", customer)
after = body["summary"]
chk(
    "REG-05",
    "bad",
    "tiket aktif tidak menambah jumlah completed",
    after["completed"] == before["completed"],
    {"before": before["completed"], "after": after["completed"]},
)

code, body, _ = call("get", "/api/tickets?limit=100", customer)
tickets = body["tickets"]
expected_completed = sum(1 for t in tickets if t["status"] == "selesai")
expected_spent = sum(t["total_amount"] for t in tickets if t["status"] == "selesai")
chk(
    "REG-05",
    "happy",
    "completed & spent_total sama dengan tiket berstatus selesai",
    after["completed"] == expected_completed and after["spent_total"] == expected_spent,
    {
        "summary": {"completed": after["completed"], "spent_total": after["spent_total"]},
        "expected": {"completed": expected_completed, "spent_total": expected_spent},
    },
)

print()
failed = [r for r in results if not r[3]]
print(f"TOTAL {len(results)} cek | PASS {len(results) - len(failed)} | FAIL {len(failed)}")
for group, kind, name, _, detail in failed:
    print(f"  - {group} [{kind}] {name} -> {detail}")
sys.exit(1 if failed else 0)
