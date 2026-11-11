"""Uji regresi optimasi: SQLite WAL, N+1, pagination, agregasi, dan aset lokal.

Jalankan dari root proyek:
    python tests/optimization_check.py
"""

import os
import sys
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(__file__).resolve().parent / ".optimization.db"
for suffix in ("", "-wal", "-shm"):
    candidate = Path(str(DB_PATH) + suffix)
    if candidate.exists():
        candidate.unlink()

os.environ["DB_ENGINE"] = "sqlite"
os.environ["DATABASE_URL"] = f"sqlite:///{DB_PATH.as_posix()}"
os.environ["AUTO_SEED"] = "true"

from sqlalchemy import event  # noqa: E402

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import (  # noqa: E402
    APPROVAL_APPROVED,
    STATUS_MENUNGGU,
    Part,
    Ticket,
    TicketItem,
    User,
    Vehicle,
)

app = create_app()
app.config["TESTING"] = True
client = app.test_client()

failures = []


def check(name, condition, detail=""):
    print(("PASS " if condition else "FAIL ") + name + ("" if condition else f" -> {detail}"))
    if not condition:
        failures.append(name)


def call(method, path, token=None, **kw):
    headers = kw.pop("headers", {})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    response = getattr(client, method)(path, headers=headers, **kw)
    return response.status_code, response


def login(email, password):
    code, response = call("post", "/api/auth/login", json={"email": email, "password": password})
    assert code == 200, (email, code, response.get_json())
    return response.get_json()["token"]


@contextmanager
def count_queries():
    counter = {"n": 0}

    def before(*_args, **_kwargs):
        counter["n"] += 1

    with app.app_context():
        engine = db.engine
    event.listen(engine, "before_cursor_execute", before)
    try:
        yield counter
    finally:
        event.remove(engine, "before_cursor_execute", before)


admin = login("admin@bisa.id", "Admin#123")

with app.app_context():
    journal_mode = db.session.execute(db.text("PRAGMA journal_mode")).scalar()
check("SQLite memakai WAL", str(journal_mode).lower() == "wal", journal_mode)

# --- N+1: tambah banyak tiket, jumlah query board harus tetap datar ---------
with app.app_context():
    budi = User.query.filter_by(email="budi@bisa.id").one()
    vehicle = Vehicle.query.filter_by(user_id=budi.id).first()
    part = Part.query.first()
    for index in range(30):
        ticket = Ticket(
            code=f"PERF-{index:04d}",
            customer_id=budi.id,
            vehicle_id=vehicle.id,
            complaint="Uji regresi N+1 pada papan mekanik.",
            status=STATUS_MENUNGGU,
        )
        db.session.add(ticket)
        db.session.flush()
        db.session.add(
            TicketItem(
                ticket_id=ticket.id,
                kind="part",
                part_id=part.id,
                name=part.name,
                qty=1,
                unit_price=part.price,
                approval_status=APPROVAL_APPROVED,
            )
        )
    db.session.commit()

with count_queries() as counter:
    code, response = call("get", "/api/workshop/board", admin)
board_queries = counter["n"]
check("board 200 setelah data bertambah", code == 200, code)
check(
    "board tidak N+1 (<= 25 query untuk 35+ tiket)",
    board_queries <= 25,
    f"{board_queries} query",
)

with count_queries() as counter:
    code, response = call("get", "/api/admin/dashboard?period=month", admin)
dashboard_queries = counter["n"]
check("dashboard 200", code == 200, code)
check(
    "dashboard memakai agregasi SQL (<= 25 query)",
    dashboard_queries <= 25,
    f"{dashboard_queries} query",
)

# --- Pagination -------------------------------------------------------------
code, response = call("get", "/api/admin/parts?limit=5", admin)
body = response.get_json()
check(
    "pagination limit + meta",
    code == 200
    and len(body["parts"]) == 5
    and body["meta"]["limit"] == 5
    and body["meta"]["total"] >= 22
    and body["meta"]["has_more"] is True,
    body.get("meta"),
)

# --- Uang bulat (NFR-15) ----------------------------------------------------
code, response = call("get", "/api/admin/dashboard?period=month", admin)
stats = response.get_json()["stats"]
check(
    "nilai rupiah dikirim sebagai integer",
    isinstance(stats["revenue"], int) and isinstance(stats["average"], (int, float)),
    stats,
)

# --- Health & aset lokal ----------------------------------------------------
code, response = call("get", "/api/health")
health = response.get_json()
check(
    "health melaporkan model",
    code == 200 and health["model"]["loaded"] is True and health["model"]["accuracy"],
    health.get("model"),
)

code, response = call("get", "/api/docs")
html = response.get_data(as_text=True)
check(
    "docs memakai aset lokal",
    code == 200 and "unpkg.com" not in html and "/static/vendor/swagger-ui/" in html,
    code,
)

# --- Kode tiket unik --------------------------------------------------------
from app.api.tickets import generate_ticket_code  # noqa: E402

with app.app_context():
    first = generate_ticket_code()
    owner = User.query.filter_by(email="budi@bisa.id").one()
    car = Vehicle.query.filter_by(user_id=owner.id).first()
    db.session.add(
        Ticket(
            code=first,
            customer_id=owner.id,
            vehicle_id=car.id,
            complaint="Penanda untuk uji nomor tiket berikutnya.",
            status=STATUS_MENUNGGU,
        )
    )
    db.session.commit()
    second = generate_ticket_code()
    check(
        "format & keunikan kode tiket",
        first.startswith("BISA-") and first != second,
        (first, second),
    )

# --- Bersihkan --------------------------------------------------------------
with app.app_context():
    db.session.remove()
    db.engine.dispose()
for suffix in ("", "-wal", "-shm"):
    candidate = Path(str(DB_PATH) + suffix)
    if candidate.exists():
        candidate.unlink()

print()
if failures:
    print(f"FAIL {len(failures)} cek: {', '.join(failures)}")
    raise SystemExit(1)
print("OK semua cek optimasi lulus.")
