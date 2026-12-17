"""Mesin diagnosis BISA (RF-04, RF-05).

Diagnosis berjalan dua lapis:

1. **Lapis machine learning** — pipeline TF-IDF + Multinomial Naive Bayes
   memilih kelas kerusakan paling mungkin dari teks keluhan. Bobot kata dan
   kombinasi bigram ditentukan oleh proses pelatihan (`train_model.py`).
2. **Lapis rule-based** — kamus gejala berskoring dipakai sebagai cadangan
   ketika model tidak yakin (probabilitas di bawah ambang), memprediksi kelas
   "tidak terpetakan", atau artefak model tidak tersedia.

Harga sparepart dan jasa selalu diambil dari master data, sehingga angka
tagihan tidak pernah berasal dari teks keluhan.
"""

import re
import threading
import unicodedata
from decimal import Decimal
from pathlib import Path

from ..models import Part, Service
from .catalog import DAMAGE_CATALOG, FALLBACK_ENTRY, MANUAL_OPTIONS

MAX_MATCHES = 3
MIN_SCORE = 2
ROUNDING = Decimal("5000")

# --- Parameter lapis machine learning -------------------------------------
MODEL_PATH = Path(__file__).with_name("damage_model.joblib")
ML_MIN_PROBABILITY = 0.45   # di bawah ini model dianggap tidak yakin
ML_MIN_SECONDARY = 0.15     # ambang kandidat kedua dan ketiga
UNKNOWN_LABEL = "INSPEKSI"

_model_cache = {"mtime": None, "artifact": None}
_model_lock = threading.Lock()


def _load_model():
    """Muat artefak model; otomatis reload bila file berubah.

    Pemeriksaan mtime membuat hasil `train_model.py` langsung dipakai tanpa
    restart server. Lock mencegah dua thread memuat artefak bersamaan.
    """
    try:
        mtime = MODEL_PATH.stat().st_mtime
    except OSError:
        mtime = None

    with _model_lock:
        if mtime is not None and _model_cache["mtime"] == mtime:
            return _model_cache["artifact"]

        artifact = None
        if mtime is not None:
            try:
                import joblib

                candidate = joblib.load(MODEL_PATH)
                if isinstance(candidate, dict) and candidate.get("pipeline") is not None:
                    artifact = candidate
            except Exception:
                artifact = None
        _model_cache["mtime"] = mtime
        _model_cache["artifact"] = artifact
        return artifact


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s-]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return f" {text.strip()} "


def _keyword_hit(haystack: str, keyword: str) -> bool:
    """Kata kunci pendek wajib cocok sebagai kata utuh agar 'ac'
    tidak menangkap 'macet' atau 'baca'."""
    keyword = keyword.lower()
    if len(keyword) <= 3:
        return re.search(rf"(?<![a-z0-9]){re.escape(keyword)}(?![a-z0-9])", haystack) is not None
    return keyword in haystack


def _score_entry(text: str, entry: dict) -> tuple[int, list[str]]:
    hits = [kw for kw in entry["keywords"] if _keyword_hit(text, kw)]
    score = sum(entry["keywords"][kw] for kw in hits)
    return score, hits


def _round_price(value: Decimal) -> Decimal:
    return (value / ROUNDING).quantize(Decimal("1")) * ROUNDING


# --- Lapis rule-based ------------------------------------------------------


def _rule_analysis(text: str):
    """Skoring kamus gejala. Mengembalikan (selected, confidence, fallback)."""
    ranked = []
    for entry in DAMAGE_CATALOG:
        score, hits = _score_entry(text, entry)
        if score >= MIN_SCORE:
            ranked.append((score, hits[0], entry))

    ranked.sort(key=lambda item: item[0], reverse=True)
    if not ranked:
        return [FALLBACK_ENTRY], {UNKNOWN_LABEL: 40}, True

    selected = [item[2] for item in ranked[:MAX_MATCHES]]
    confidence = {
        item[2]["code"]: min(96, 52 + min(item[0], 8) * 5)
        for item in ranked[:MAX_MATCHES]
    }
    return selected, confidence, False


# --- Lapis machine learning ------------------------------------------------


def _ml_analysis(text: str):
    """Klasifikasi kerusakan. Mengembalikan (selected, confidence, probabilitas)
    atau None bila model tidak yakin."""
    artifact = _load_model()
    if not artifact:
        return None

    pipeline = artifact["pipeline"]
    unknown = artifact.get("unknown_label", UNKNOWN_LABEL)

    try:
        probabilities = pipeline.predict_proba([text])[0]
        classes = list(pipeline.classes_)
    except Exception:
        return None

    order = sorted(range(len(classes)), key=lambda i: probabilities[i], reverse=True)
    top_label = classes[order[0]]
    top_probability = float(probabilities[order[0]])

    if top_label == unknown or top_probability < ML_MIN_PROBABILITY:
        return None

    by_code = {entry["code"]: entry for entry in DAMAGE_CATALOG}
    selected, confidence = [], {}
    for index in order[:MAX_MATCHES]:
        code = classes[index]
        probability = float(probabilities[index])
        if code == unknown or probability < ML_MIN_SECONDARY:
            continue
        entry = by_code.get(code)
        if not entry:
            continue
        selected.append(entry)
        confidence[code] = int(min(96, max(41, round(probability * 100))))

    if not selected:
        return None
    return selected, confidence, top_probability


def engine_status() -> dict:
    """Status mesin diagnosis untuk health check (tanpa membocorkan isi model)."""
    artifact = _load_model()
    if not artifact:
        return {
            "loaded": False,
            "classifier": "rule-based",
            "artifact": MODEL_PATH.name,
            "accuracy": None,
        }
    return {
        "loaded": True,
        "classifier": artifact.get("algorithm", "TF-IDF + Naive Bayes"),
        "artifact": MODEL_PATH.name,
        "accuracy": artifact.get("accuracy"),
        "unknown_label": artifact.get("unknown_label", UNKNOWN_LABEL),
    }


def _engine_info(method: str) -> dict:
    artifact = _load_model()
    if artifact:
        return {
            "decision": method,
            "classifier": artifact.get("algorithm", "TF-IDF + Naive Bayes"),
            "model_accuracy": artifact.get("accuracy"),
            "fallback_engine": "rule-based",
        }
    return {
        "decision": method,
        "classifier": "rule-based",
        "model_accuracy": None,
        "fallback_engine": None,
    }


# --- Alur utama ------------------------------------------------------------


def analyze(complaint: str, manual_code: str | None = None) -> dict:
    """Hasilkan analisis lengkap siap dikirim ke front-end."""
    text = _normalize(complaint)
    method = "rule"

    if manual_code:
        entry = next((item for item in DAMAGE_CATALOG if item["code"] == manual_code), None)
        if entry is None:
            selected = [FALLBACK_ENTRY]
            confidence_map = {UNKNOWN_LABEL: 40}
            fallback = True
            method = "fallback"
        else:
            selected = [entry]
            confidence_map = {entry["code"]: 96}
            fallback = False
            method = "manual"
    else:
        prediction = _ml_analysis(text)
        if prediction:
            selected, confidence_map, _probability = prediction
            fallback = False
            method = "ml"
        else:
            selected, confidence_map, fallback = _rule_analysis(text)
            method = "fallback" if fallback else "rule"

    # --- Kumpulkan item unik -------------------------------------------------
    part_codes: list[str] = []
    service_codes: list[str] = []
    for entry in selected:
        for code in entry["parts"]:
            if code not in part_codes:
                part_codes.append(code)
        for code in entry["services"]:
            if code not in service_codes:
                service_codes.append(code)

    parts = (
        Part.query.filter(Part.code.in_(part_codes), Part.is_active.is_(True)).all()
        if part_codes
        else []
    )
    services = (
        Service.query.filter(
            Service.code.in_(service_codes), Service.is_active.is_(True)
        ).all()
        if service_codes
        else []
    )
    parts_by_code = {p.code: p for p in parts}
    services_by_code = {s.code: s for s in services}

    items = []
    missing_prices = []
    subtotal = Decimal("0")

    for code in part_codes:
        part = parts_by_code.get(code)
        if not part:
            continue
        items.append(
            {
                "kind": "part",
                "code": part.code,
                "part_id": part.id,
                "name": part.name,
                "qty": 1,
                "unit_price": float(part.price),
                "price": float(part.price),
                "stock": part.stock,
                "available": part.stock > 0 and part.is_active,
            }
        )
        subtotal += Decimal(part.price)

    for code in service_codes:
        service = services_by_code.get(code)
        if not service:
            continue
        if float(service.price) <= 0:
            missing_prices.append(service.name)
        items.append(
            {
                "kind": "service",
                "code": service.code,
                "service_id": service.id,
                "name": service.name,
                "qty": 1,
                "unit_price": float(service.price),
                "price": float(service.price),
            }
        )
        subtotal += Decimal(service.price)

    if subtotal <= 0:
        estimate_min = Decimal("0")
        estimate_max = Decimal("0")
    else:
        estimate_min = _round_price(subtotal * Decimal("0.95"))
        estimate_max = _round_price(subtotal * Decimal("1.15"))

    damages = [
        {
            "code": entry["code"],
            "name": entry["name"],
            "severity": entry["severity"],
            "advice": entry["advice"],
            "confidence": confidence_map.get(entry["code"], 50),
        }
        for entry in selected
    ]

    summary = " · ".join(d["name"] for d in damages[:2])

    return {
        "complaint": complaint.strip(),
        "fallback": fallback,
        "summary": summary,
        "damages": damages,
        "items": items,
        "estimate_min": float(estimate_min),
        "estimate_max": float(estimate_max),
        "missing_prices": missing_prices,
        "manual_options": MANUAL_OPTIONS,
        "method": method,
        "engine": _engine_info(method),
        "note": (
            "Hasil ini adalah estimasi awal berbasis teks keluhan, bukan vonis final. "
            "Mekanik tetap melakukan inspeksi langsung sebelum pengerjaan."
        ),
    }
