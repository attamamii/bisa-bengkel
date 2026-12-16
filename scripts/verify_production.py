"""Verifikasi E2E publik BISA (1 alur bersih, hemat kuota PythonAnywhere).

Jalankan dari root proyek:
    python scripts/verify_production.py
    python scripts/verify_production.py --base-url https://attamami.pythonanywhere.com

Setelah web app di PythonAnywhere di-reload, cek persistensi tiket:
    python scripts/verify_production.py --followup-ticket-id <ID>

Skrip hanya memakai pustaka standar (urllib) dan TIDAK menyimpan token atau
kata sandi ke berkas bukti. Bukti JSON ditulis ke docs/bukti/.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import platform
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BASE = "https://attamami.pythonanywhere.com"
WITA = dt.timezone(dt.timedelta(hours=8))  # UTC+8, WITA (Makassar)

ACCOUNTS = {
    "admin": ("admin@bisa.id", "Admin#123", "admin"),
    "mekanik": ("andi@bisa.id", "Mekanik#123", "mekanik"),
    "customer": ("budi@bisa.id", "Customer#123", "customer"),
}

LICENSE_PLATE = "DD 1234 AB"
MASKED_PHONE_BUDI = "0812-****-7893"


class Client:
    def __init__(self, base_url: str, timeout: int = 40):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def request(self, method: str, path: str, token: str | None = None,
                body: dict | None = None, headers: dict | None = None):
        url = self.base_url + path
        hdrs = {"User-Agent": "BISA-Production-Verifier/1.0"}
        if headers:
            hdrs.update(headers)
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        if token:
            hdrs["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return resp.status, dict(resp.headers.items()), resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers.items()), exc.read()

    def json(self, method: str, path: str, token: str | None = None,
             body: dict | None = None):
        status, headers, raw = self.request(method, path, token=token, body=body)
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except Exception:
            parsed = {"_raw": raw[:400].decode("utf-8", "replace")}
        return status, parsed, headers


def git_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True
        ).strip()
    except Exception:
        return "unknown"


class Recorder:
    def __init__(self):
        self.checks: list[dict] = []

    def check(self, cid: str, category: str, name: str, passed: bool,
              expected: str = "", actual: str = "") -> bool:
        passed = bool(passed)
        print(f"{'PASS' if passed else 'FAIL'} [{category}] {name}")
        if not passed:
            print(f"     expected: {expected}")
            print(f"     actual  : {actual}")
        self.checks.append({
            "id": cid,
            "category": category,
            "name": name,
            "passed": passed,
            "expected": expected,
            "actual": actual,
        })
        return passed


def run(base_url: str, out_path: Path | None) -> int:
    client = Client(base_url)
    rec = Recorder()
    artifacts: dict = {}
    now = dt.datetime.now(WITA)

    # ---------------------------------------------------------------- health
    h_status, health, _ = client.json("GET", "/api/health")
    artifacts["health"] = {"status_code": h_status, "body": health}
    rec.check(
        "PROD-01", "health", "GET /api/health -> 200, status ok, database ok, model.loaded true, SQLite",
        h_status == 200
        and health.get("status") == "ok"
        and health.get("database") == "ok"
        and bool((health.get("model") or {}).get("loaded"))
        and "SQLite" in str(health.get("engine", "")),
        "200 | status=ok | database=ok | model.loaded=true | engine=SQLite (bisa.db)",
        f"{h_status} | {json.dumps(health, ensure_ascii=False)[:300]}",
    )

    # ---------------------------------------------------------------- logins
    tokens: dict[str, str] = {}
    logins = []
    for role, (email, password, expected_role) in ACCOUNTS.items():
        st, body, _ = client.json("POST", "/api/auth/login",
                                  body={"email": email, "password": password})
        ok = st == 200 and body.get("token") and (body.get("user") or {}).get("role") == expected_role
        if ok:
            tokens[role] = body["token"]
        logins.append({
            "email": email,
            "expected_role": expected_role,
            "status_code": st,
            "role": (body.get("user") or {}).get("role"),
            "token_received": bool(body.get("token")),
        })
        rec.check(
            f"PROD-02-{role}", "auth", f"Login {role} ({email}) -> 200 + token + role {expected_role}",
            ok, f"200 | role={expected_role} | token ada",
            f"{st} | role={(body.get('user') or {}).get('role')} | token_received={bool(body.get('token'))}",
        )
    artifacts["logins"] = logins
    if len(tokens) != 3:
        print("Login gagal; alur E2E dihentikan.")
        return finalize(rec, artifacts, base_url, now, out_path)

    admin, mekanik, customer = tokens["admin"], tokens["mekanik"], tokens["customer"]

    # ----------------------------------------------------------- role guards
    st, body, _ = client.json("GET", "/api/admin/parts", token=customer)
    rec.check("PROD-03", "security", "Customer akses /api/admin/parts -> 403",
              st == 403, "403", f"{st} | {str(body)[:140]}")
    st, body, _ = client.json("GET", "/api/auth/me")
    rec.check("PROD-04", "security", "GET /api/auth/me tanpa token -> 401",
              st == 401, "401", f"{st} | {str(body)[:140]}")
    st, body, _ = client.json("GET", "/api/auth/me", token="token-palsu")
    rec.check("PROD-05", "security", "GET /api/auth/me token palsu -> 401",
              st == 401, "401", f"{st} | {str(body)[:140]}")

    # -------------------------------------------------------------- kendaraan
    st, body, _ = client.json("GET", "/api/customer/vehicles", token=customer)
    vehicles = body.get("vehicles") or []
    vehicle_id = None
    if st == 200:
        match = [v for v in vehicles if v.get("plate_number") == LICENSE_PLATE]
        if match:
            vehicle_id = match[0]["id"]
        elif vehicles:
            vehicle_id = vehicles[0]["id"]
    if vehicle_id is None and st == 200:
        st_v, body_v, _ = client.json(
            "POST", "/api/customer/vehicles", token=customer,
            body={"plate_number": "DD 1234 AB", "brand": "Toyota", "model": "Avanza G", "year": 2019},
        )
        if st_v == 201:
            vehicle_id = body_v["vehicle"]["id"]
    rec.check("PROD-06", "e2e", "Customer punya kendaraan untuk tiket",
              st == 200 and vehicle_id is not None,
              "kendaraan tersedia", f"{st} | {str(body)[:160]}")

    # ---------------------------------------------------- analisis AI + fallback
    complaint = "rem bunyi berdecit saat ngerem"
    st, body, _ = client.json(
        "POST", "/api/customer/analyze", token=customer,
        body={"complaint": complaint, "vehicle_id": vehicle_id},
    )
    analysis = (body.get("result") or {}) if st == 200 else {}
    items = analysis.get("items") or []
    damages = analysis.get("damages") or []
    catalog_total = sum(float(i.get("unit_price", 0)) * int(i.get("qty", 1)) for i in items)
    rec.check(
        "PROD-07", "ai", "Analisis keluhan jelas -> 200, diagnosis + item + estimasi",
        st == 200 and bool(damages) and bool(items)
        and float(analysis.get("estimate_min", 0)) > 0
        and float(analysis.get("estimate_max", 0)) > float(analysis.get("estimate_min", 0)),
        "200 | damages & items tidak kosong | estimate_min < estimate_max",
        f"{st} | {json.dumps(analysis, ensure_ascii=False)[:260]}",
    )
    artifacts["analysis_clear"] = {
        "status_code": st,
        "complaint": complaint,
        "method": analysis.get("method"),
        "classifier": (analysis.get("engine") or {}).get("classifier"),
        "fallback": analysis.get("fallback"),
        "summary": analysis.get("summary"),
        "damages": [d.get("name") for d in damages],
        "item_names": [i.get("name") for i in items],
        "estimate_min": analysis.get("estimate_min"),
        "estimate_max": analysis.get("estimate_max"),
        "catalog_total": catalog_total,
    }

    st, body, _ = client.json(
        "POST", "/api/customer/analyze", token=customer,
        body={"complaint": "mobil saya rusak", "vehicle_id": vehicle_id},
    )
    unknown = (body.get("result") or {}) if st == 200 else {}
    rec.check(
        "PROD-08", "ai", "Keluhan tidak dikenal -> 200, fallback true (bukan 500)",
        st == 200 and unknown.get("fallback") is True,
        "200 | result.fallback=true",
        f"{st} | {json.dumps(unknown, ensure_ascii=False)[:220]}",
    )
    artifacts["analysis_unknown"] = {
        "status_code": st,
        "complaint": "mobil saya rusak",
        "fallback": unknown.get("fallback"),
        "summary": unknown.get("summary"),
        "method": unknown.get("method"),
    }

    # ------------------------------------------------ buat tiket + integritas harga
    manipulated_items = []
    for item in items:
        payload_item = {
            "qty": item.get("qty", 1),
            "unit_price": 1,
            "price": 1,
            "name": "HARGA PALSU",
        }
        if item.get("part_id"):
            payload_item["part_id"] = item["part_id"]
        if item.get("service_id"):
            payload_item["service_id"] = item["service_id"]
        manipulated_items.append(payload_item)

    st, body, _ = client.json(
        "POST", "/api/tickets", token=customer,
        body={
            "vehicle_id": vehicle_id,
            "complaint": complaint,
            "items": manipulated_items,
            "estimate_min": 1,
            "estimate_max": 1,
        },
    )
    ticket = (body.get("ticket") or {}) if st == 201 else {}
    ticket_id = ticket.get("id")
    ticket_code = ticket.get("code", "")
    total_created = ticket.get("total_amount")
    rec.check(
        "PROD-09", "e2e", "Customer buat tiket -> 201, kode BISA-YYMMDD-NNN, status menunggu",
        st == 201 and bool(re.fullmatch(r"BISA-\d{6}-\d{3}", ticket_code))
        and ticket.get("status") == "menunggu",
        "201 | BISA-YYMMDD-NNN | status=menunggu",
        f"{st} | code={ticket_code} | status={ticket.get('status')} | {str(body)[:200]}",
    )
    rec.check(
        "PROD-10", "integrity", "Manipulasi unit_price/name klien diabaikan; total = harga katalog",
        st == 201 and catalog_total > 0 and float(total_created or 0) == catalog_total
        and all(i.get("name") != "HARGA PALSU" for i in (ticket.get("items") or [])),
        f"total={catalog_total} (dari katalog server)",
        f"total={total_created} | items={[(i.get('name'), i.get('unit_price')) for i in (ticket.get('items') or [])][:4]}",
    )
    artifacts["ticket_created"] = {
        "status_code": st,
        "ticket_id": ticket_id,
        "ticket_code": ticket_code,
        "status": ticket.get("status"),
        "total_amount": total_created,
        "expected_catalog_total": catalog_total,
        "sent_unit_price": 1,
    }
    if ticket_id is None:
        print("Tiket gagal dibuat; alur E2E dihentikan.")
        return finalize(rec, artifacts, base_url, now, out_path)

    # ------------------------------------------------------------ papan mekanik
    st, board, _ = client.json("GET", "/api/workshop/board", token=mekanik)
    buckets = (board.get("buckets") or {}) if st == 200 else {}
    rec.check(
        "PROD-11", "e2e", "Mekanik buka board -> 3 bucket tersedia",
        st == 200 and set(buckets) == {"menunggu", "dikerjakan", "selesai_pengerjaan"},
        "200 | menunggu, dikerjakan, selesai_pengerjaan",
        f"{st} | {list(buckets)} | {str(board)[:160]}",
    )

    st, body, _ = client.json(
        "POST", f"/api/workshop/tickets/{ticket_id}/claim", token=mekanik
    )
    rec.check(
        "PROD-12", "e2e", "Mekanik klaim tiket -> status dikerjakan",
        st == 200 and (body.get("ticket") or {}).get("status") == "dikerjakan",
        "200 | status=dikerjakan",
        f"{st} | status={(body.get('ticket') or {}).get('status')} | {str(body)[:160]}",
    )

    # Pilih 2 sparepart dengan stok cukup dari katalog publik.
    st_cat, catalog, _ = client.json("GET", "/api/workshop/catalog/parts", token=mekanik)
    parts = [p for p in (catalog.get("parts") or []) if p.get("is_active", True) and int(p.get("stock", 0)) >= 2]
    if len(parts) < 2:
        parts = [p for p in (catalog.get("parts") or []) if int(p.get("stock", 0)) >= 2]
    part_approve = parts[0] if len(parts) >= 1 else None
    part_reject = parts[1] if len(parts) >= 2 else None
    rec.check(
        "PROD-13", "e2e", "Katalog sparepart menyediakan 2 item berstok untuk uji approval",
        st_cat == 200 and part_approve is not None and part_reject is not None,
        "2 sparepart aktif dengan stok >= 2",
        f"{st_cat} | {len(parts)} item cocok",
    )

    pending_ids: list[int] = []
    if part_approve and part_reject:
        for idx, part in enumerate((part_approve, part_reject), start=1):
            st, body, _ = client.json(
                "POST", f"/api/workshop/tickets/{ticket_id}/items", token=mekanik,
                body={
                    "kind": "part",
                    "part_id": part["id"],
                    "qty": 1,
                    "reason": f"Pengecekan mekanik: {part['name']} aus (uji E2E {idx})",
                },
            )
            added = body.get("ticket") or {}
            rec.check(
                f"PROD-14-{idx}", "e2e", f"Mekanik ajukan tambahan {part['name']} + alasan -> 201 PENDING",
                st == 201 and added.get("pending_count") == idx,
                f"201 | pending_count={idx}",
                f"{st} | pending_count={added.get('pending_count')} | {str(body)[:160]}",
            )
            if st == 201:
                new_pending = [
                    i for i in added.get("items", [])
                    if i.get("approval_status") == "pending" and i.get("id") not in pending_ids
                ]
                if new_pending:
                    pending_ids.append(new_pending[-1]["id"])

    # Total belum berubah selama pending.
    st, body, _ = client.json("GET", f"/api/tickets/{ticket_id}", token=mekanik)
    detail_m = body.get("ticket") or {}
    rec.check(
        "PROD-15", "integrity", "Item PENDING belum menambah total tagihan",
        st == 200 and detail_m.get("pending_count") == 2
        and float(detail_m.get("total_amount", 0)) == float(total_created or 0),
        f"pending_count=2 | total tetap {total_created}",
        f"{st} | pending={detail_m.get('pending_count')} | total={detail_m.get('total_amount')}",
    )

    masked_phone = ((detail_m.get("customer") or {}).get("phone")) if st == 200 else None
    rec.check(
        "PROD-16", "privacy", "Masking nomor HP customer di endpoint mekanik (0812-****-7893)",
        bool(re.fullmatch(r"\d{4}-\*{4}-\d{4}", str(masked_phone or "")))
        and masked_phone == MASKED_PHONE_BUDI,
        MASKED_PHONE_BUDI,
        str(masked_phone),
    )
    artifacts["masked_phone"] = masked_phone

    # Finish saat masih ada PENDING harus 409.
    st, body, _ = client.json(
        "POST", f"/api/workshop/tickets/{ticket_id}/finish", token=mekanik
    )
    rec.check(
        "PROD-17", "e2e", "Mekanik selesaikan saat item masih PENDING -> 409",
        st == 409, "409", f"{st} | {str(body)[:160]}",
    )

    # Customer lihat item pending, lalu setuju 1 & tolak 1.
    st, body, _ = client.json("GET", f"/api/tickets/{ticket_id}", token=customer)
    detail_c = body.get("ticket") or {}
    pending_items = [
        i for i in detail_c.get("items", [])
        if i.get("approval_status") == "pending"
    ]
    rec.check(
        "PROD-18", "e2e", "Customer melihat 2 item pending, total belum berubah",
        st == 200 and len(pending_items) == 2
        and float(detail_c.get("total_amount", 0)) == float(total_created or 0),
        f"2 item pending | total={total_created}",
        f"{st} | pending={len(pending_items)} | total={detail_c.get('total_amount')}",
    )

    total_after_approve = None
    if len(pending_items) >= 2:
        approve_item, reject_item = pending_items[0], pending_items[1]
        st, body, _ = client.json(
            "POST", f"/api/tickets/{ticket_id}/decision", token=customer,
            body={"item_id": approve_item["id"], "decision": "approved"},
        )
        after_approve = (body.get("ticket") or {}) if st == 200 else {}
        expected_after_approve = float(total_created or 0) + float(approve_item["subtotal"])
        total_after_approve = after_approve.get("total_amount")
        rec.check(
            "PROD-19", "e2e", "Customer setuju item 1 -> total naik tepat sebesar subtotal item",
            st == 200
            and float(total_after_approve or 0) == expected_after_approve
            and after_approve.get("pending_count") == 1,
            f"200 | total={expected_after_approve} | pending_count=1",
            f"{st} | total={total_after_approve} | pending={after_approve.get('pending_count')}",
        )

        st, body, _ = client.json(
            "POST", f"/api/tickets/{ticket_id}/decision", token=customer,
            body={"item_id": reject_item["id"], "decision": "rejected"},
        )
        after_reject = (body.get("ticket") or {}) if st == 200 else {}
        rec.check(
            "PROD-20", "integrity", "Customer tolak item 2 -> total TIDAK bertambah (item rejected diabaikan)",
            st == 200
            and float(after_reject.get("total_amount", 0)) == expected_after_approve
            and after_reject.get("pending_count") == 0,
            f"200 | total tetap {expected_after_approve} | pending_count=0",
            f"{st} | total={after_reject.get('total_amount')} | pending={after_reject.get('pending_count')}",
        )

        # Respons ulang item yang sudah diputuskan harus 409.
        st, body, _ = client.json(
            "POST", f"/api/tickets/{ticket_id}/decision", token=customer,
            body={"item_id": reject_item["id"], "decision": "approved"},
        )
        rec.check(
            "PROD-21", "e2e", "Customer respons ulang item yang sudah diputuskan -> 409",
            st == 409, "409", f"{st} | {str(body)[:140]}",
        )

    # Mekanik selesaikan setelah tidak ada pending.
    st, body, _ = client.json(
        "POST", f"/api/workshop/tickets/{ticket_id}/finish", token=mekanik
    )
    rec.check(
        "PROD-22", "e2e", "Mekanik selesaikan tiket setelah semua item diputuskan -> selesai_pengerjaan",
        st == 200 and (body.get("ticket") or {}).get("status") == "selesai_pengerjaan",
        "200 | status=selesai_pengerjaan",
        f"{st} | status={(body.get('ticket') or {}).get('status')} | {str(body)[:140]}",
    )

    # Stok sebelum bayar.
    def part_stock(part_id: int, code: str):
        q = urllib.parse.quote(code)
        st_p, body_p, _ = client.json("GET", f"/api/admin/parts?q={q}", token=admin)
        if st_p != 200:
            return None
        for p in body_p.get("parts", []):
            if p.get("id") == part_id:
                return p.get("stock")
        return None

    stock_approve_before = part_stock(part_approve["id"], part_approve["code"]) if part_approve else None
    stock_reject_before = part_stock(part_reject["id"], part_reject["code"]) if part_reject else None

    # Bayar tiket.
    st, body, _ = client.json(
        "POST", f"/api/admin/cashier/{ticket_id}/pay", token=admin,
        body={"method": "tunai"},
    )
    paid = (body.get("ticket") or {}) if st == 200 else {}
    invoice_number = paid.get("invoice_number")
    total_paid = paid.get("total_amount")
    rec.check(
        "PROD-23", "e2e", "Admin bayar tiket -> 200, status selesai, nomor nota terbit",
        st == 200 and paid.get("status") == "selesai"
        and bool(re.match(r"^INV-\d{6}-\d{4,}$", str(invoice_number or ""))),
        "200 | status=selesai | INV-YYMMDD-NNNN",
        f"{st} | status={paid.get('status')} | invoice={invoice_number} | {str(body)[:140]}",
    )

    stock_approve_after = part_stock(part_approve["id"], part_approve["code"]) if part_approve else None
    stock_reject_after = part_stock(part_reject["id"], part_reject["code"]) if part_reject else None
    rec.check(
        "PROD-24", "integrity", "Stok sparepart approved berkurang tepat 1, sparepart rejected tetap",
        stock_approve_before is not None and stock_approve_after == stock_approve_before - 1
        and stock_reject_before is not None and stock_reject_after == stock_reject_before,
        f"approved {stock_approve_before}->{stock_approve_before - 1 if stock_approve_before is not None else '?'}; rejected tetap {stock_reject_before}",
        f"approved {stock_approve_before}->{stock_approve_after}; rejected {stock_reject_before}->{stock_reject_after}",
    )

    # Bayar ulang harus 409 dan stok tidak berubah lagi.
    st, body, _ = client.json(
        "POST", f"/api/admin/cashier/{ticket_id}/pay", token=admin,
        body={"method": "tunai"},
    )
    stock_approve_after2 = part_stock(part_approve["id"], part_approve["code"]) if part_approve else None
    rec.check(
        "PROD-25", "integrity", "Bayar ulang tiket yang sama -> 409, stok tidak terpotong lagi",
        st == 409 and stock_approve_after2 == stock_approve_after,
        "409 | stok tetap",
        f"{st} | stok {stock_approve_after}->{stock_approve_after2} | {str(body)[:140]}",
    )
    artifacts["payment"] = {
        "status_code": st,
        "ticket_id": ticket_id,
        "ticket_code": ticket_code,
        "invoice_number": invoice_number,
        "total_paid": total_paid,
        "total_after_approve": total_after_approve,
        "method": paid.get("payment_method"),
        "stock": {
            "approved_part": {
                "code": part_approve["code"] if part_approve else None,
                "name": part_approve["name"] if part_approve else None,
                "before": stock_approve_before,
                "after_first_pay": stock_approve_after,
                "after_second_pay": stock_approve_after2,
            },
            "rejected_part": {
                "code": part_reject["code"] if part_reject else None,
                "name": part_reject["name"] if part_reject else None,
                "before": stock_reject_before,
                "after_first_pay": stock_reject_after,
            },
        },
        "second_pay_status": st,
    }

    # Nota digital + akses mekanik ke nota harus 403.
    st, body, _ = client.json("GET", f"/api/tickets/{ticket_id}/nota", token=customer)
    nota = (body.get("nota") or {}) if st == 200 else {}
    nota_items = nota.get("items") or []
    rec.check(
        "PROD-26", "e2e", "Nota digital berisi nomor invoice + total, tanpa item rejected",
        st == 200 and nota.get("invoice_number") == invoice_number
        and float(nota.get("total", 0)) == float(total_paid or 0)
        and all(i.get("approval_status") != "rejected" for i in nota_items),
        f"200 | invoice={invoice_number} | total={total_paid} | tanpa rejected",
        f"{st} | invoice={nota.get('invoice_number')} | total={nota.get('total')} | statuses={[i.get('approval_status') for i in nota_items]}",
    )
    artifacts["nota"] = {
        "status_code": st,
        "invoice_number": nota.get("invoice_number"),
        "total": nota.get("total"),
        "item_names": [i.get("name") for i in nota_items],
        "payment_method": nota.get("payment_method"),
    }
    st, body, _ = client.json("GET", f"/api/tickets/{ticket_id}/nota", token=mekanik)
    rec.check("PROD-27", "security", "Mekanik tidak boleh membuka nota -> 403",
              st == 403, "403", f"{st} | {str(body)[:140]}")

    # ------------------------------------------------------------- ekspor CSV
    st, headers, raw = client.request("GET", "/api/admin/dashboard/export.csv?period=today", token=admin)
    csv_text = raw.decode("utf-8-sig", "replace")
    ctype = next((v for k, v in headers.items() if k.lower() == "content-type"), "")
    lines = [ln for ln in csv_text.splitlines() if ln.strip()]
    header_line = lines[0] if lines else ""
    total_line = lines[-1] if lines else ""
    rec.check(
        "PROD-28", "e2e", "Ekspor CSV -> 200 text/csv, ada header, baris TOTAL, dan invoice tiket",
        st == 200 and "text/csv" in ctype.lower()
        and "Nomor Nota" in header_line and "TOTAL" in total_line
        and str(invoice_number) in csv_text,
        "200 | text/csv | header Nomor Nota | baris TOTAL | invoice tiket ada",
        f"{st} | {ctype} | header={header_line[:80]} | total={total_line[:80]} | invoice_ada={str(invoice_number) in csv_text}",
    )
    artifacts["csv"] = {
        "status_code": st,
        "content_type": ctype,
        "header": header_line,
        "total_row": total_line,
        "contains_invoice": str(invoice_number) in csv_text,
    }

    # ------------------------------------------------------- audit trail/events
    st, body, _ = client.json("GET", f"/api/tickets/{ticket_id}", token=customer)
    events = ((body.get("ticket") or {}).get("events") or []) if st == 200 else []
    kinds = [e.get("kind") for e in events]
    required_kinds = {"created", "claimed", "item_requested", "item_approved", "item_rejected", "finished", "paid"}
    rec.check(
        "PROD-29", "audit", "ticket_events mencatat seluruh perubahan status & approval",
        st == 200 and required_kinds.issubset(set(kinds)),
        f"event mencakup {sorted(required_kinds)}",
        f"{st} | kinds={kinds}",
    )
    artifacts["audit_events"] = {
        "count": len(events),
        "kinds": kinds,
        "messages": [e.get("message") for e in events],
    }

    # ----------------------------------------------------------- cross-cutting
    spa_paths = ["/", "/customer", "/mekanik", "/admin"]
    spa_results = []
    for path in spa_paths:
        st_s, hdr_s, raw_s = client.request("GET", path)
        ctype_s = next((v for k, v in hdr_s.items() if k.lower() == "content-type"), "")
        ok_s = st_s == 200 and "text/html" in ctype_s.lower() and b'id="app"' in raw_s
        spa_results.append({"path": path, "status_code": st_s, "content_type": ctype_s, "ok": ok_s})
    rec.check(
        "PROD-30", "spa", "GET /, /customer, /mekanik, /admin -> 200 index SPA (hash route aman di-refresh)",
        all(r["ok"] for r in spa_results),
        "semua 200 text/html berisi #app (fragment #/... tidak dikirim ke server)",
        json.dumps(spa_results, ensure_ascii=False),
    )
    st, headers_docs, raw_docs = client.request("GET", "/api/docs")
    docs_html = raw_docs.decode("utf-8", "replace")
    docs_ok = st == 200 and 'id="swagger-ui"' in docs_html and "swagger-ui-bundle.js" in docs_html
    st_spec, spec, _ = client.json("GET", "/api/openapi.json")
    rec.check(
        "PROD-31", "docs", "/api/docs dan /api/openapi.json terbuka",
        docs_ok and st_spec == 200 and "paths" in spec,
        "200 Swagger UI (div #swagger-ui + bundle lokal) | 200 OpenAPI JSON",
        f"docs={st} swagger_ui={docs_ok} | spec={st_spec} paths={len(spec.get('paths', {})) if isinstance(spec, dict) else '?'}",
    )
    st, headers_html, raw_html = client.request("GET", "/")
    html = raw_html.decode("utf-8", "replace")
    st_css, _, raw_css = client.request("GET", "/static/css/app.css")
    css = raw_css.decode("utf-8", "replace") if st_css == 200 else ""
    rec.check(
        "PROD-32", "mobile", "Viewport mobile & CSS tombol >= 44 px tersaji dari URL publik",
        st == 200 and 'name="viewport"' in html
        and st_css == 200 and "min-height: 48px" in css and "min-height: 44px" in css,
        "viewport meta ada | .btn min-height 48px, .btn--sm/--icon 44px",
        f"html={st} viewport={'name=\"viewport\"' in html} | css={st_css} 48px={'min-height: 48px' in css} 44px={'min-height: 44px' in css}",
    )

    # ------------------------------------------------- logout + revoked token
    st, body, _ = client.json("POST", "/api/auth/logout", token=customer)
    st_after, body_after, _ = client.json("GET", "/api/auth/me", token=customer)
    rec.check(
        "PROD-33", "security", "Logout mencabut token (revoked_tokens); token lama ditolak 401",
        st == 200 and st_after == 401,
        "logout 200 | /me dengan token lama 401",
        f"logout={st} | me_setelah_logout={st_after} | {str(body_after)[:140]}",
    )

    # ---------------------------------------------------------------- limits
    artifacts["known_limits"] = [
        "SELECT ... FOR UPDATE tidak aktif di SQLite (no-op); keamanan demo bertumpu pada transaksi + single-writer SQLite.",
        "Uji beban 50 koneksi bersamaan belum dilakukan (NFR-12 belum dibuktikan).",
        "Uptime 24/7 tidak dijamin oleh free tier PythonAnywhere (tidak ada SLA).",
        "Rate limit in-memory per worker; TRUST_PROXY=1 diverifikasi dari konfigurasi, bukan uji spam di produksi.",
        "Akurasi AI 99,35% berasal dari korpus sintetis (5-fold CV 99,41%, 1.535 sampel), bukan keluhan pelanggan nyata.",
    ]

    return finalize(rec, artifacts, base_url, now, out_path)


def finalize(rec: Recorder, artifacts: dict, base_url: str, now: dt.datetime,
             out_path: Path | None) -> int:
    total = len(rec.checks)
    passed = sum(1 for c in rec.checks if c["passed"])
    failed = [c for c in rec.checks if not c["passed"]]
    evidence = {
        "meta": {
            "base_url": base_url,
            "health_url": base_url.rstrip("/") + "/api/health",
            "executed_at_wita": now.isoformat(timespec="seconds"),
            "commit": git_commit(),
            "environment": {
                "python": platform.python_version(),
                "platform": platform.platform(),
            },
            "note": "Satu alur E2E bersih; token dan kata sandi tidak disimpan.",
        },
        "summary": {
            "total": total,
            "pass": passed,
            "fail": len(failed),
            "failed_ids": [c["id"] for c in failed],
        },
        "checks": rec.checks,
        "artifacts": artifacts,
    }
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nBukti JSON ditulis ke: {out_path}")
    print(f"\nTOTAL {total} cek | PASS {passed} | FAIL {len(failed)}")
    for c in failed:
        print(f"  - {c['id']} {c['name']} -> {c['actual']}")
    return 1 if failed else 0


def followup(base_url: str, ticket_id: int, out_path: Path | None) -> int:
    """Cek ringan setelah web app PythonAnywhere di-reload (persistensi data)."""
    client = Client(base_url)
    email, password, _ = ACCOUNTS["customer"]
    st_login, body_login, _ = client.json(
        "POST", "/api/auth/login", body={"email": email, "password": password}
    )
    if st_login != 200 or not body_login.get("token"):
        print(f"FAIL login untuk cek persistensi: {st_login} {str(body_login)[:160]}")
        return 1
    token = body_login["token"]
    st_t, body_t, _ = client.json("GET", f"/api/tickets/{ticket_id}", token=token)
    st_n, body_n, _ = client.json("GET", f"/api/tickets/{ticket_id}/nota", token=token)
    ticket = (body_t.get("ticket") or {}) if st_t == 200 else {}
    nota = (body_n.get("nota") or {}) if st_n == 200 else {}
    ok = (
        st_t == 200
        and ticket.get("status") == "selesai"
        and bool(ticket.get("invoice_number"))
        and st_n == 200
        and nota.get("invoice_number") == ticket.get("invoice_number")
    )
    result = {
        "checked_at_wita": dt.datetime.now(WITA).isoformat(timespec="seconds"),
        "ticket_id": ticket_id,
        "ticket_check": {
            "status_code": st_t,
            "code": ticket.get("code"),
            "status": ticket.get("status"),
            "invoice_number": ticket.get("invoice_number"),
        },
        "nota_check": {
            "status_code": st_n,
            "invoice_number": nota.get("invoice_number"),
            "total": nota.get("total"),
        },
        "persistence_confirmed": ok,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Bukti persistensi ditulis ke: {out_path}")
    print("PASS: data tiket & nota tetap ada setelah reload." if ok else "FAIL: tiket/nota tidak ditemukan setelah reload.")
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Verifikasi produksi BISA")
    parser.add_argument("--base-url", default=DEFAULT_BASE)
    parser.add_argument("--out", default="")
    parser.add_argument("--followup-ticket-id", type=int, default=0)
    args = parser.parse_args()

    stamp = dt.datetime.now(WITA).strftime("%Y-%m-%d")
    if args.followup_ticket_id:
        out = Path(args.out) if args.out else ROOT / "docs" / "bukti" / f"persistensi-{stamp}.json"
        return followup(args.base_url, args.followup_ticket_id, out)

    out = Path(args.out) if args.out else ROOT / "docs" / "bukti" / f"produksi-{stamp}.json"
    return run(args.base_url, out)


if __name__ == "__main__":
    sys.exit(main())
