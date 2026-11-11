"""Titik masuk aplikasi BISA.

Jalankan:
    python run.py
"""

import os

from app import create_app

app = create_app()

# Muat model lebih awal supaya permintaan analisis pertama tidak lambat
# (impor scikit-learn + joblib memakan beberapa detik pada disk dingin).
if os.getenv("WARMUP_MODEL", "1").strip().lower() in {"1", "true", "yes"}:
    from app.ai.engine import engine_status

    _model = engine_status()
    print(f"Model diagnosis: {_model['classifier']} (loaded={_model['loaded']})")

if __name__ == "__main__":
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "0") == "1"

    # Waitress adalah server produksi ringan untuk Windows. Mode ini dipakai
    # bila USE_WAITRESS=1; tanpa paket waitress, aplikasi tetap bisa jalan
    # memakai server pengembangan Flask.
    use_waitress = os.getenv("USE_WAITRESS", "0").strip().lower() in {"1", "true", "yes"}
    if use_waitress and not debug:
        try:
            from waitress import serve
        except ImportError:
            print("waitress belum terpasang. Jalankan: pip install waitress")
        else:
            threads = int(os.getenv("WAITRESS_THREADS", "8"))
            print(f"BISA berjalan dengan Waitress di http://{host}:{port} ({threads} thread)")
            serve(app, host=host, port=port, threads=threads)
            raise SystemExit(0)

    app.run(host=host, port=port, debug=debug)
