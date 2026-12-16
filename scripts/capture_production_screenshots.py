#!/usr/bin/env python3
"""Ambil screenshot bukti produksi BISA dalam satu sesi peramban.

Skrip ini hanya alat dokumentasi: tidak mengubah kode aplikasi, tidak
menyimpan token/kata sandi, dan tidak menuliskan kredensial ke layar atau
berkas. Login memakai tombol akun demo pada halaman login sehingga kata
sandi tidak pernah diketik atau dicatat oleh skrip.

Contoh pemakaian:
    python scripts/capture_production_screenshots.py
    python scripts/capture_production_screenshots.py --headed

Hasil disimpan di docs/bukti/ dengan nama baku 01-... s.d. 13-....
Laporan pemeriksaan ditulis ke docs/bukti/screenshot-capture-<tanggal>.json.

Catatan kuota PythonAnywhere: jalankan sekali saja. Skrip memakai satu sesi
peramban, tanpa muat ulang berulang, dan tanpa pengulangan permintaan.
"""

from __future__ import annotations

import argparse
import json
import re
import struct
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import Browser, Page, Playwright, sync_playwright

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BASE_URL = "https://attamami.pythonanywhere.com"
WITA = timezone(timedelta(hours=8))

DESKTOP = {"width": 1440, "height": 900}
MOBILE = {"width": 390, "height": 844}

ROLE_EMAIL = {
    "customer": "budi@bisa.id",
    "mekanik": "andi@bisa.id",
    "admin": "admin@bisa.id",
}
ROLE_HOME = {"customer": "#/customer", "mekanik": "#/mekanik", "admin": "#/admin"}
ROLE_READY = {"customer": "#analyzeForm", "mekanik": ".kanban", "admin": "#periodRow"}

COMPLAINT_NORMAL = "rem depan bunyi berdecit dan pedal terasa blong saat mengerem"
COMPLAINT_FALLBACK = "mobil saya terasa aneh saja akhir-akhir ini, tolong dicek menyeluruh ya"

ERROR_MARKERS = (
    "Terjadi kesalahan",
    "Halaman tidak ditemukan",
    "500 Internal Server Error",
    "502 Bad Gateway",
    "503 Service Unavailable",
    "504 Gateway Timeout",
)

EXPECTED_FILES = (
    "01-landing.png",
    "02-login.png",
    "03-customer-beranda.png",
    "04-ai-diagnosis.png",
    "05-ai-fallback.png",
    "06-tiket-pending-approval.png",
    "07-mekanik-board.png",
    "08-admin-kasir.png",
    "09-nota-digital.png",
    "10-health.png",
    "11-api-docs.png",
    "12-mobile-landing.png",
    "13-mobile-board.png",
)


def now_wita() -> datetime:
    return datetime.now(WITA)


def png_dimensions(path: Path) -> tuple[int | None, int | None]:
    """Baca lebar/tinggi PNG tanpa dependensi tambahan."""
    try:
        with path.open("rb") as handle:
            head = handle.read(24)
        if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n":
            return None, None
        return struct.unpack(">I", head[16:20])[0], struct.unpack(">I", head[20:24])[0]
    except OSError:
        return None, None


class Runner:
    def __init__(
        self,
        page: Page,
        base_url: str,
        out_dir: Path,
        timeout_ms: int,
        nota_ticket_id: int,
    ) -> None:
        self.page = page
        self.base_url = base_url.rstrip("/")
        self.out_dir = out_dir
        self.timeout = timeout_ms
        self.nota_ticket_id = nota_ticket_id
        self.current_role: str | None = None
        self.new_ticket_id: int | None = None
        self.invoice_number: str | None = None
        self.results: list[dict] = []
        self.stages: list[dict] = []
        self.failures: list[dict] = []
        self.http_errors: list[dict] = []
        self.warnings: list[str] = []
        self._shot_marker = 0
        page.on("response", self._on_response)

    # ------------------------------------------------------------------ HTTP

    def _on_response(self, response) -> None:  # noqa: ANN001 - tipe Playwright
        try:
            status = response.status
        except Exception:
            return
        if status >= 400:
            self.http_errors.append(
                {"status": status, "url": response.url.split("?")[0], "type": "server" if status >= 500 else "client"}
            )

    # ------------------------------------------------------------- Navigasi

    def goto_hash(self, hash_path: str, ready_selector: str) -> None:
        page = self.page
        if page.evaluate("() => location.hash") != hash_path:
            page.evaluate("(target) => { location.hash = target; }", hash_path)
        page.wait_for_selector(ready_selector, state="visible", timeout=self.timeout)

    def login_as(self, role: str) -> None:
        page = self.page
        if self.current_role == role:
            return
        if page.locator("#logoutBtn").count():
            self.logout()
        if page.locator("#loginForm").count() == 0:
            page.goto(self.base_url + "/", wait_until="domcontentloaded")
            page.wait_for_timeout(800)
            if page.locator("#logoutBtn").count():
                self.logout()
            if page.locator("#loginForm").count() == 0:
                self.goto_hash("#/login", "#loginForm")
        page.click(f'[data-demo="{ROLE_EMAIL[role]}"]')
        page.click("#loginBtn")
        page.wait_for_function("(target) => location.hash === target", arg=ROLE_HOME[role], timeout=self.timeout)
        page.wait_for_selector(ROLE_READY[role], state="visible", timeout=self.timeout)
        self.current_role = role
        # Toast (keluar, akun demo, selamat datang) bertahan 3,8 detik.
        page.wait_for_timeout(4300)

    def logout(self) -> None:
        page = self.page
        if page.locator(".modal").count():
            page.keyboard.press("Escape")
            page.wait_for_timeout(200)
        button = page.locator("#logoutBtn")
        if button.count():
            button.first.click()
        page.wait_for_function("() => location.hash === '#/login'", timeout=self.timeout)
        page.wait_for_selector("#loginForm", state="visible", timeout=self.timeout)
        self.current_role = None

    # ------------------------------------------------------------ Screenshot

    def shot(
        self,
        filename: str,
        *,
        full_page: bool = True,
        mobile: bool = False,
        expect_selector: str | None = None,
        expect_text: str | None = None,
        note: str = "",
    ) -> None:
        page = self.page
        page.wait_for_timeout(250)
        body = page.inner_text("body")
        problems: list[str] = []

        for marker in ERROR_MARKERS:
            if marker.lower() in body.lower():
                problems.append(f"teks error pada halaman: {marker}")
        if len(body.strip()) < 40:
            problems.append("halaman tampak kosong (teks sangat pendek)")
        if expect_selector and page.locator(expect_selector).count() == 0:
            problems.append(f"selector tidak ditemukan: {expect_selector}")
        # inner_text mengikuti text-transform CSS (banyak judul ditulis kapital),
        # jadi pencocokan teks dilakukan tanpa membedakan huruf besar/kecil.
        if expect_text and expect_text.casefold() not in body.casefold():
            problems.append(f"teks tidak ditemukan: {expect_text}")

        path = self.out_dir / filename
        if full_page:
            # Header memakai position: sticky. Saat tangkapan halaman penuh,
            # elemen sticky bisa tergambar di tengah halaman; jadikan statis
            # hanya selama pemotretan agar hasilnya rapi.
            page.evaluate(
                """() => {
                    if (document.getElementById('__capture_static_nav')) return;
                    const style = document.createElement('style');
                    style.id = '__capture_static_nav';
                    style.textContent = '.nav { position: static !important; }';
                    document.head.appendChild(style);
                }"""
            )
        try:
            page.screenshot(path=str(path), full_page=full_page, animations="disabled", caret="hide")
        finally:
            if full_page:
                page.evaluate(
                    "() => { const el = document.getElementById('__capture_static_nav'); if (el) el.remove(); }"
                )
        size = path.stat().st_size
        width, height = png_dimensions(path)
        if size < 12000:
            problems.append(f"berkas screenshot terlalu kecil ({size} byte)")
        if mobile and not full_page and (width, height) != (MOBILE["width"], MOBILE["height"]):
            problems.append(f"dimensi mobile tak sesuai: {width}x{height}")

        new_errors = self.http_errors[self._shot_marker :]
        self._shot_marker = len(self.http_errors)
        if any(item["status"] >= 500 for item in new_errors):
            problems.append("ada respons HTTP >= 500 saat memuat halaman")
        if any(item["status"] < 500 for item in new_errors):
            self.warnings.append(f"{filename}: respons HTTP 4xx ({', '.join(str(i['status']) for i in new_errors if i['status'] < 500)})")

        status = "OK" if not problems else "FAIL"
        self.results.append(
            {
                "file": filename,
                "status": status,
                "url": page.url,
                "width": width,
                "height": height,
                "bytes": size,
                "full_page": full_page,
                "note": note,
                "problems": problems,
                "http_errors": new_errors,
            }
        )
        print(f"[{status}] {filename} ({size:,} byte, {width}x{height})" + (f" -> {'; '.join(problems)}" if problems else ""))

    def mobile_shot(self, filename: str, *, expect_selector: str | None = None, scroll_to: str | None = None) -> None:
        page = self.page
        page.set_viewport_size(MOBILE)
        page.wait_for_timeout(450)
        if scroll_to:
            # Sisakan ruang untuk header sticky (nav + hazard) di atas konten.
            page.evaluate(
                """(selector) => {
                    const el = document.querySelector(selector);
                    if (!el) return;
                    const nav = document.querySelector('.nav');
                    const offset = (nav ? nav.getBoundingClientRect().height : 100) + 12;
                    const top = el.getBoundingClientRect().top + window.scrollY - offset;
                    window.scrollTo(0, Math.max(0, top));
                }""",
                scroll_to,
            )
            page.wait_for_timeout(350)
        else:
            page.evaluate("() => window.scrollTo(0, 0)")
            page.wait_for_timeout(250)
        self.shot(filename, full_page=False, mobile=True, expect_selector=expect_selector)
        page.set_viewport_size(DESKTOP)
        page.wait_for_timeout(300)

    # --------------------------------------------------------------- Tahapan

    def stage(self, label: str, func) -> None:  # noqa: ANN001 - callable
        try:
            func()
            self.stages.append({"stage": label, "status": "ok"})
        except Exception as exc:  # noqa: BLE001 - lanjutkan tahap lain
            message = f"{type(exc).__name__}: {exc}"
            self.stages.append({"stage": label, "status": "failed", "error": message[:600]})
            self.failures.append({"stage": label, "error": message[:600]})
            print(f"[GAGAL] {label}: {message}")
            try:
                if self.page.locator(".modal").count():
                    self.page.keyboard.press("Escape")
                    self.page.wait_for_timeout(200)
            except Exception:
                pass

    def capture_landing(self) -> None:
        page = self.page
        page.goto(self.base_url + "/", wait_until="domcontentloaded")
        page.wait_for_selector(".hero", state="visible", timeout=self.timeout)
        page.wait_for_timeout(700)
        self.shot("01-landing.png", expect_selector=".hero")
        self.mobile_shot("12-mobile-landing.png", expect_selector=".hero")

    def capture_login_page(self) -> None:
        if self.page.locator("#loginForm").count() == 0:
            self.goto_hash("#/login", "#loginForm")
        self.page.wait_for_timeout(400)
        self.shot("02-login.png", expect_selector="#loginForm", expect_text="Akun demo")

    def capture_customer_home(self) -> None:
        self.login_as("customer")
        self.page.wait_for_timeout(500)
        self.shot("03-customer-beranda.png", expect_selector="#analyzeForm")

    def select_vehicle(self) -> None:
        select = self.page.locator("#analyzeForm select[name='vehicle_id']")
        if select.count() == 0:
            raise RuntimeError("Form analisis atau pilihan kendaraan tidak tersedia.")
        if not select.input_value():
            if select.locator("option").count() < 2:
                raise RuntimeError("Akun customer belum memiliki kendaraan.")
            select.select_option(index=1)

    def analyze(self, complaint: str) -> None:
        page = self.page
        self.select_vehicle()
        page.fill("#complaint", complaint)
        page.click("#analyzeBtn")
        page.wait_for_selector("#resultSection", state="visible", timeout=self.timeout)
        page.wait_for_function(
            "() => { const b = document.querySelector('#analyzeBtn'); return b && !b.disabled; }",
            timeout=self.timeout,
        )
        page.wait_for_timeout(4300)  # biarkan toast (3,8 detik) hilang

    def capture_ai_diagnosis(self) -> None:
        page = self.page
        self.analyze(COMPLAINT_NORMAL)
        self.shot("04-ai-diagnosis.png", expect_selector="#resultSection", expect_text="Hasil analisis")

        page.click("#createTicketBtn")
        page.wait_for_function(
            "() => /^#\\/customer\\/tiket\\/\\d+$/.test(location.hash)",
            timeout=self.timeout,
        )
        match = re.search(r"/tiket/(\d+)", page.evaluate("() => location.hash"))
        if not match:
            raise RuntimeError("ID tiket baru tidak ditemukan pada URL.")
        self.new_ticket_id = int(match.group(1))
        page.wait_for_selector("#page a[href='#/customer/tiket']", state="visible", timeout=self.timeout)
        page.wait_for_timeout(500)

    def capture_ai_fallback(self) -> None:
        self.goto_hash("#/customer", "#analyzeForm")
        self.analyze(COMPLAINT_FALLBACK)
        self.shot(
            "05-ai-fallback.png",
            expect_selector="#resultSection",
            expect_text="Keluhan belum dikenali otomatis",
        )

    def capture_mechanic_board(self) -> None:
        self.login_as("mekanik")
        self.page.wait_for_timeout(500)
        self.shot("07-mekanik-board.png", expect_selector=".kanban")
        self.mobile_shot("13-mobile-board.png", expect_selector=".kanban", scroll_to=".kanban")

    def build_pending_approval(self) -> None:
        page = self.page
        if not self.new_ticket_id:
            raise RuntimeError("Tiket baru dari tahap AI belum tersedia.")

        self.goto_hash(f"#/mekanik/tiket/{self.new_ticket_id}", "#claimBtn")
        page.click("#claimBtn")
        page.wait_for_selector("#addItemBtn", state="visible", timeout=self.timeout)
        page.wait_for_timeout(600)

        page.click("#addItemBtn")
        page.wait_for_selector("#addItemForm", state="visible", timeout=self.timeout)
        page.wait_for_selector("#itemResults [data-pick]", state="visible", timeout=self.timeout)
        picked = page.evaluate(
            """() => {
                const buttons = Array.from(document.querySelectorAll('#itemResults [data-pick]'));
                const inStock = (b) => Number(b.dataset.stock || 0) > 0;
                const target =
                    buttons.find((b) => /kampas rem/i.test(b.dataset.name || '') && inStock(b)) ||
                    buttons.find((b) => /kampas/i.test(b.dataset.name || '') && inStock(b)) ||
                    buttons.find(inStock) ||
                    buttons[0];
                if (!target) return null;
                target.click();
                return target.dataset.name || '';
            }"""
        )
        if not picked:
            raise RuntimeError("Tidak ada sparepart/jasa yang bisa diajukan.")
        page.fill("#reason", "Kampas rem aus tidak rata saat dibongkar, perlu diganti.")
        page.click("#submitItem")
        page.wait_for_selector("#addItemForm", state="hidden", timeout=self.timeout)
        page.wait_for_function(
            "() => document.body.innerText.includes('menunggu persetujuan pelanggan')",
            timeout=self.timeout,
        )
        page.wait_for_timeout(4200)

        self.login_as("customer")
        page.wait_for_selector("[data-approve]", state="visible", timeout=self.timeout)
        page.wait_for_timeout(600)
        self.shot(
            "06-tiket-pending-approval.png",
            expect_selector="[data-approve]",
            expect_text="menunggu persetujuan",
            note=f"tiket {self.new_ticket_id}",
        )

        # Setujui agar tiket dapat diselesaikan dan muncul di meja kasir.
        page.locator("[data-approve]").first.click()
        page.wait_for_function("() => !document.querySelector('[data-approve]')", timeout=self.timeout)
        page.wait_for_timeout(800)

    def prepare_cashier(self) -> None:
        page = self.page
        if not self.new_ticket_id:
            raise RuntimeError("Tiket baru dari tahap AI belum tersedia.")

        self.login_as("mekanik")
        self.goto_hash(f"#/mekanik/tiket/{self.new_ticket_id}", "#finishBtn")
        page.click("#finishBtn")
        page.wait_for_function(
            "() => document.body.innerText.includes('masuk meja kasir')",
            timeout=self.timeout,
        )
        page.wait_for_timeout(800)

        self.login_as("admin")
        self.goto_hash("#/admin/kasir", "text=Siap dibayar.")
        page.wait_for_timeout(600)
        payable = page.locator("[data-pay]").count()
        if not payable:
            self.warnings.append("Kasir tidak menampilkan tiket siap bayar saat screenshot 08.")
        self.shot(
            "08-admin-kasir.png",
            expect_text="Siap dibayar.",
            note=f"tiket siap bayar: {payable}",
        )

    def capture_nota(self) -> None:
        page = self.page
        self.goto_hash(f"#/nota/{self.nota_ticket_id}", ".nota-sheet")
        page.wait_for_function("() => document.body.innerText.includes('INV-')", timeout=self.timeout)
        page.wait_for_timeout(400)
        match = re.search(r"INV-\d{6}-\d{4}", page.inner_text("body"))
        if match:
            self.invoice_number = match.group(0)
        self.shot(
            "09-nota-digital.png",
            expect_selector=".nota-sheet",
            expect_text="Nota digital",
            note=self.invoice_number or "",
        )

    def capture_health(self) -> None:
        page = self.page
        response = page.goto(self.base_url + "/api/health", wait_until="domcontentloaded")
        if response is None or response.status != 200:
            raise RuntimeError(f"/api/health mengembalikan status {getattr(response, 'status', 'unknown')}.")
        body = page.inner_text("body")
        try:
            payload = json.loads(body)
        except json.JSONDecodeError as exc:
            raise RuntimeError("Respons /api/health bukan JSON yang valid.") from exc
        if payload.get("status") not in {"ok", "degraded"}:
            raise RuntimeError(f"Status health tidak dikenal: {payload.get('status')!r}.")
        self.shot(
            "10-health.png",
            full_page=False,
            expect_text='"database"',
            note=f"status={payload.get('status')}, database={payload.get('database')}",
        )

    def capture_api_docs(self) -> None:
        page = self.page
        response = page.goto(self.base_url + "/api/docs", wait_until="domcontentloaded")
        if response is None or response.status != 200:
            raise RuntimeError(f"/api/docs mengembalikan status {getattr(response, 'status', 'unknown')}.")
        page.wait_for_selector(".swagger-ui .info", state="visible", timeout=self.timeout)
        # Swagger UI memakai docExpansion: "none"; buka satu grup agar daftar
        # endpoint ikut terlihat pada screenshot.
        tag = page.locator(".opblock-tag").first
        if tag.count():
            tag.click()
            page.wait_for_selector(".opblock", state="visible", timeout=self.timeout)
        page.wait_for_timeout(800)
        self.shot("11-api-docs.png", full_page=False, expect_text="BISA")

    def run(self) -> None:
        self.stage("landing (desktop + mobile)", self.capture_landing)
        self.stage("halaman login", self.capture_login_page)
        self.stage("beranda customer", self.capture_customer_home)
        self.stage("diagnosis AI", self.capture_ai_diagnosis)
        self.stage("fallback AI", self.capture_ai_fallback)
        self.stage("papan mekanik (desktop + mobile)", self.capture_mechanic_board)
        self.stage("tiket menunggu persetujuan", self.build_pending_approval)
        self.stage("kasir admin", self.prepare_cashier)
        self.stage("nota digital", self.capture_nota)
        self.stage("health check", self.capture_health)
        self.stage("dokumentasi API", self.capture_api_docs)

    # ---------------------------------------------------------------- Laporan

    def write_report(self) -> Path:
        captured_at = now_wita()
        captured_files = {item["file"] for item in self.results}
        missing = [name for name in EXPECTED_FILES if name not in captured_files]
        failed = [item["file"] for item in self.results if item["status"] != "OK"]
        unique_http: dict[tuple[int, str], dict] = {}
        for item in self.http_errors:
            unique_http[(item["status"], item["url"])] = item

        report = {
            "captured_at_wita": captured_at.isoformat(timespec="seconds"),
            "base_url": self.base_url,
            "desktop_viewport": f"{DESKTOP['width']}x{DESKTOP['height']}",
            "mobile_viewport": f"{MOBILE['width']}x{MOBILE['height']}",
            "new_ticket_id": self.new_ticket_id,
            "nota_ticket_id": self.nota_ticket_id,
            "invoice_number": self.invoice_number,
            "screenshots": self.results,
            "missing_files": missing,
            "failed_screenshots": failed,
            "stages": self.stages,
            "failures": self.failures,
            "warnings": self.warnings,
            "http_errors": list(unique_http.values()),
            "manual_screenshots": [
                "PythonAnywhere Error Log (diperiksa manual di dashboard)",
                "GitHub Actions (diperiksa manual di tab Actions)",
            ],
        }
        path = self.out_dir / f"screenshot-capture-{captured_at.strftime('%Y-%m-%d')}.json"
        path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return path


def launch_browser(playwright: Playwright, headed: bool) -> Browser:
    """Pakai Chrome/Edge terpasang; jatuh ke Chromium bawaan Playwright."""
    common = {"headless": not headed, "args": ["--hide-scrollbars"]}
    for channel in ("chrome", "msedge"):
        try:
            return playwright.chromium.launch(channel=channel, **common)
        except Exception:
            continue
    try:
        return playwright.chromium.launch(**common)
    except Exception as exc:  # noqa: BLE001
        raise SystemExit(
            "Tidak ada peramban yang bisa dipakai. Pasang Google Chrome, atau jalankan "
            "`python -m playwright install chromium` sekali di mesin lokal."
        ) from exc


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Ambil screenshot bukti produksi BISA.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="URL aplikasi (default: produksi).")
    parser.add_argument("--out-dir", default=str(REPO_ROOT / "docs" / "bukti"), help="Folder tujuan screenshot.")
    parser.add_argument("--timeout", type=int, default=60, help="Batas tunggu per langkah (detik).")
    parser.add_argument("--nota-ticket-id", type=int, default=7, help="ID tiket untuk screenshot nota (default: 7).")
    parser.add_argument("--headed", action="store_true", help="Tampilkan jendela peramban.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    timeout_ms = args.timeout * 1000

    with sync_playwright() as playwright:
        browser = launch_browser(playwright, args.headed)
        context = browser.new_context(
            viewport=DESKTOP,
            device_scale_factor=1,
            locale="id-ID",
            timezone_id="Asia/Makassar",
        )
        page = context.new_page()
        page.set_default_timeout(timeout_ms)
        page.set_default_navigation_timeout(timeout_ms)
        runner = Runner(page, args.base_url, out_dir, timeout_ms, args.nota_ticket_id)
        try:
            runner.run()
        finally:
            report_path = runner.write_report()
            browser.close()

    failed = [item for item in runner.results if item["status"] != "OK"]
    missing = [name for name in EXPECTED_FILES if name not in {item["file"] for item in runner.results}]
    print("\nLaporan:", report_path)
    print(f"Screenshot OK: {len(runner.results) - len(failed)}/{len(EXPECTED_FILES)}")
    if missing:
        print("Belum terambil:", ", ".join(missing))
    if failed:
        print("Perlu diperiksa:", ", ".join(item["file"] for item in failed))
    if runner.failures:
        print("Tahap gagal:", ", ".join(item["stage"] for item in runner.failures))
    return 0 if not failed and not missing and not runner.failures else 1


if __name__ == "__main__":
    sys.exit(main())
