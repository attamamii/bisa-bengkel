"""Pelatihan model klasifikasi kerusakan BISA.

Alur:
1. Bangkitkan korpus keluhan berlabel dari kamus gejala pada `catalog.py`.
2. Latih pipeline TF-IDF (unigram + bigram) + Multinomial Naive Bayes.
3. Evaluasi dengan split tahan-uji dan validasi silang 5 lipat.
4. Simpan artefak ke `damage_model.joblib`.

Jalankan dari root proyek:

    python -m app.ai.train_model

Korpus dibangkitkan dari katalog, bukan dari data pelanggan sungguhan, karena
belum ada dataset keluhan berlabel. Konsekuensinya model belajar kosakata gejala
yang sama dengan mesin rule-based, tetapi bobot kata dan kombinasi bigram
ditentukan oleh proses pelatihan, bukan ditulis tangan.
"""

from __future__ import annotations

import random
from datetime import datetime, timezone
from pathlib import Path

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import accuracy_score, classification_report
from sklearn.model_selection import cross_val_score, train_test_split
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import Pipeline

from .catalog import DAMAGE_CATALOG
from .engine import _normalize

UNKNOWN_LABEL = "INSPEKSI"
OUT_PATH = Path(__file__).with_name("damage_model.joblib")

SUBJECTS = [
    "motor saya",
    "mobil saya",
    "kendaraan saya",
    "motor harian saya",
    "mobil keluarga saya",
    "kendaraan ini",
]

TEMPLATES = [
    "{k1} dan {k2}",
    "{k1} terus {k2}",
    "{s} {k1} saat dipakai",
    "{s} {k1} kalau jalan",
    "kenapa ya {s} {k1} dan {k2}",
    "{k1}, {k2}, itu kenapa",
    "sudah {k1} tapi masih {k2}",
    "{s} {k1} banget",
    "{k1} sejak kemarin dan {k2}",
    "tolong cek {s}, {k1} dan {k2}",
    "{s} {k2} waktu {k1}",
    "keluhannya {k1} dan {k2}",
]

SINGLE_TEMPLATES = [
    "{s} {k1}",
    "{k1}",
    "kenapa {k1}",
    "{s} {k1} terus",
    "keluhan {k1}",
]

# Kalimat yang tidak memuat gejala apa pun. Dipakai agar model punya kelas
# "tidak terpetakan" dan tidak memaksa memberi vonis pada keluhan kabur.
NEGATIVE_SENTENCES = [
    "mobil saya rusak",
    "motor saya rusak",
    "kendaraan saya rusak",
    "mobil saya baik baik saja",
    "motor saya tidak ada masalah",
    "kendaraan saya normal",
    "saya mau tanya harga servis",
    "berapa biaya perbaikan",
    "mau booking servis besok",
    "terima kasih",
    "pelayanan bagus",
    "saya tidak tahu apa yang rusak",
    "tolong bantu saya",
    "saya baru beli motor",
    "alamat bengkel di mana",
    "jam buka bengkel sampai kapan",
    "mobil saya sudah lama tidak dipakai",
    "saya mau servis rutin",
    "motor saya mau dicuci",
    "kapan bisa datang ke bengkel",
    "saya ingin bertanya",
    "apakah bisa antar jemput",
    "mobil saya mau dijual",
    "saya butuh rekomendasi bengkel",
    "motor saya baru sampai rumah",
    "terima kasih atas bantuannya",
    "saya mau ganti plat nomor",
    "bengkel buka hari minggu",
    "saya mau bayar tagihan",
    "mobil saya sedang diparkir",
]


def _sentence(rng: random.Random, template: str, k1: str, k2: str = "") -> str:
    return template.format(k1=k1, k2=k2, s=rng.choice(SUBJECTS)).strip()


def build_dataset(seed: int = 42) -> tuple[list[str], list[str]]:
    rng = random.Random(seed)
    texts: list[str] = []
    labels: list[str] = []

    for entry in DAMAGE_CATALOG:
        code = entry["code"]
        keywords = list(entry["keywords"].keys())

        for kw in keywords:
            for template in SINGLE_TEMPLATES:
                texts.append(_sentence(rng, template, kw))
                labels.append(code)

        for _ in range(90):
            k1, k2 = rng.sample(keywords, 2)
            texts.append(_sentence(rng, rng.choice(TEMPLATES), k1, k2))
            labels.append(code)

    for base in NEGATIVE_SENTENCES:
        texts.append(base)
        labels.append(UNKNOWN_LABEL)
        for subject in SUBJECTS:
            texts.append(f"{base} {subject}")
            labels.append(UNKNOWN_LABEL)

    return texts, labels


def main() -> None:
    texts, labels = build_dataset()
    normalized = [_normalize(t) for t in texts]

    x_train, x_test, y_train, y_test = train_test_split(
        normalized, labels, test_size=0.2, random_state=42, stratify=labels
    )

    pipeline = Pipeline(
        [
            ("tfidf", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1)),
            ("nb", MultinomialNB(alpha=0.3)),
        ]
    )
    pipeline.fit(x_train, y_train)

    pred = pipeline.predict(x_test)
    accuracy = accuracy_score(y_test, pred)
    cv = cross_val_score(pipeline, normalized, labels, cv=5, scoring="accuracy")

    print(f"sampel latih     : {len(x_train)}")
    print(f"sampel uji       : {len(x_test)}")
    print(f"akurasi uji      : {accuracy:.4f}")
    print(f"validasi silang  : {cv.mean():.4f} +/- {cv.std():.4f}")
    print()
    print(classification_report(y_test, pred, zero_division=0))

    pipeline.fit(normalized, labels)

    artifact = {
        "pipeline": pipeline,
        "labels": list(pipeline.classes_),
        "unknown_label": UNKNOWN_LABEL,
        "accuracy": round(float(accuracy), 4),
        "cv_accuracy": round(float(cv.mean()), 4),
        "samples": len(normalized),
        "algorithm": "TF-IDF (1-2 gram) + Multinomial Naive Bayes",
        "trained_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    joblib.dump(artifact, OUT_PATH)
    print(f"model tersimpan  : {OUT_PATH}")


if __name__ == "__main__":
    main()
